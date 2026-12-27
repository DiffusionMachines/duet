// Host-side differential checker. Only the input vectors are written to BAR0.
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <unistd.h>
#include <string.h>
#include <fpga_pci.h>
#include <fpga_mgmt.h>
#include <utils/lcd.h>
static pci_bar_handle_t bar=PCI_BAR_HANDLE_INIT;
static void ensure(int valid,const char *err) {
    if(!valid) {fprintf(stderr,"FAIL %s\n",err); exit(2);}
}
static uint32_t getreg(uint32_t offset) {
    uint32_t v=0;
    ensure(!fpga_pci_peek(bar,offset,&v),"PCI read");
    return v;
}
static void putreg(uint32_t offset,uint32_t v) {
    ensure(!fpga_pci_poke(bar,offset,v),"PCI write");
}
static int replay(char *name,unsigned cycles,unsigned nin,unsigned nout,int save) {
    unsigned i,ev,tick,v;
    char path[160];
    snprintf(path,sizeof(path),"vectors/%s.stim",name);
    FILE *sf=fopen(path,"r");
    snprintf(path,sizeof(path),"vectors/%s.expect",name);
    FILE *ex=fopen(path,"r");
    ensure(sf && ex && nin>0 && nin<=32768 && nout<=32768,"trace files or bounds");
    unsigned request=getreg(4)^1;
    for(i=0;i<nin;i++) {
        ensure(fscanf(sf,"%x",&v)==1,"vector truncated");
        ensure((v>>31)==(i==nin-1),"terminator");
        putreg(0x20000+4*i,v);
    }
    fclose(sf);
    putreg(4,1);
    uint32_t status=0;
    for(i=0;i<30000;i++) {
        status=getreg(8);
        if((status>>4)==request && (status&3)==2) break;
        usleep(100);
    }
    // Core not changing anymore. Allow status bits to settle in the host clock domain.
    usleep(50);
    status=getreg(8);
    printf("%s status=%02x ",name,status);
    ensure(status==((request<<4)|10),"bad done, overflow or lock");
    unsigned got=getreg(12),duration=getreg(16);
    printf("cycles=%u input_records=%u output_changes=%u ",duration,nin,got);
    ensure(got<=32768,"bad event count");
    unsigned errors=0;
    FILE *out=NULL;
    if(save) {snprintf(path,sizeof(path),"result/%s.capture",name);out=fopen(path,"w");ensure(out!=NULL,"capture file");}
    for(ev=0;ev<got;ev++) {
        uint32_t ts=getreg(0x40000+4*ev);
        uint32_t data=getreg(0x60000+4*ev);
        if(out) fprintf(out,"%u %06x\n",ts,data);
        if(fscanf(ex,"%u %x",&tick,&v)!=2 || tick!=ts || v!=data) {
            if(errors==0) printf("\nfirst difference #%u expected %u %06x got %u %06x\n",ev,tick,v,ts,data);
            errors++;
        }
    }
    if(out) fclose(out);
    fclose(ex);
    errors+=got!=nout || cycles!=duration;
    printf("%s (%u differences)\n",errors?"FAIL":"PASS",errors);
    return errors!=0;
}
int main(void) {
    setvbuf(stdout,NULL,_IONBF,0);
    ensure(!log_init("duet"),"log_init");
    ensure(!log_attach(&logger_stdout,NULL,0),"log_attach");
    ensure(!fpga_mgmt_init(),"mgmt init");
    ensure(!fpga_pci_attach(0,FPGA_APP_PF,APP_PF_BAR0,0,&bar),"OCL attach");
    printf("OCL identification %08x\n",getreg(0));
    ensure(getreg(0)==0x44554554,"Duet ID");
    ensure((getreg(8)&9)==8,"core clock unavailable");
    unsigned failures=0;
    for(int round=1;round<=3;round++) {
        unsigned cases=0,clocks=0,events=0,cycles,nin,nout;
        char name[80];
        FILE *f=fopen("vectors/index.txt","r");ensure(f!=NULL,"index");
        while(fscanf(f,"%79s %u %u %u",name,&cycles,&nin,&nout)==4) {
            failures+=replay(name,cycles,nin,nout,round==1);
            clocks+=cycles;events+=nout;cases++;
        }
        fclose(f);
        ensure(cases==18,"incomplete set");
        printf("round=%d cases=%u cycles=%u transitions=%u failed_so_far=%u\n",round,cases,clocks,events,failures);
    }
    ensure(!fpga_pci_detach(bar),"detach");
    ensure(!failures,"pin mismatches");
    puts("DUET_F2_PASS");
    return 0;
}
