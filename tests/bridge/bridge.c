#include "cert.h"
typedef void *Ref;typedef unsigned U;typedef unsigned char B;typedef long L;
extern int check_registers(void),yunx_never_called(void);extern const void *yunx_missing_cell;
extern Ref CFDataCreate(Ref,const void*,L),SecCertificateCreateWithData(Ref,Ref);
volatile void *unused_fn=(void*)&yunx_never_called;
extern Ref SCNetworkReachabilityCreateWithAddress(Ref,const void*),SCNetworkReachabilityCreateWithName(Ref,const char*),CFRunLoopGetCurrent(void),CFRetain(Ref),SecPolicyCreateBasicX509(void);
extern int CFRunLoopRunInMode(Ref,double,B);extern B SCNetworkReachabilityGetFlags(Ref,U*),SCNetworkReachabilitySetCallback(Ref,void(*)(Ref,U,void*),void*),SCNetworkReachabilityScheduleWithRunLoop(Ref,Ref,Ref),SCNetworkReachabilityUnscheduleFromRunLoop(Ref,Ref,Ref),SecTrustEvaluateWithError(Ref,Ref*);
extern int SecItemCopyMatching(Ref,Ref*),SecKeychainCopyDefault(Ref*),SecCodeCopySelf(U,Ref*),SecCodeCheckValidity(Ref,U,Ref),SecTrustCreateWithCertificates(Ref,Ref,Ref*);extern long CFErrorGetCode(Ref);
extern void CFRelease(Ref);extern Ref kCFRunLoopDefaultMode;extern unsigned bootstrap_port;
extern int fork(void),pipe(int*),close(int),waitpid(int,int*,int),mach_port_allocate(U,U,U*),mach_port_insert_right(U,U,U,U),mach_msg_send(void*),mach_msg(void*,U,U,U,U,U,U),getpid(void),getppid(void);
extern L read(int,void*,unsigned long),write(int,const void*,unsigned long);extern void _exit(int);
static int notified=0;static void cb(Ref p,U f,void*i){if(p && f==2 && i==&notified)notified++;}
static volatile U private_value=137;
static int machinery(void){unsigned dst=0,reply=0,extra=0;int fds[2],status=-1,parent=getpid();
 if(pipe(fds)||mach_port_allocate(1,1,&dst)||mach_port_insert_right(1,dst,dst,20))return 20;
 int sub=fork();if(sub<0)return 21;
 if(!sub){close(fds[0]);private_value=934;if(getppid()!=parent||getpid()==parent||mach_port_allocate(1,1,&reply)||mach_port_allocate(1,1,&extra))_exit(22);
 U req[11]={0x80000000u|19|(21<<8),44,dst,reply,0,349,1,extra,0,20<<16,0xfeed};if(mach_msg_send(req))_exit(23);
 U ans[16]={0};if(mach_msg(ans,0x102,0,sizeof(ans),reply,2500,0)||ans[5]!=350||ans[6]!=0xbeef)_exit(24);
 char c='K';if(write(fds[1],&c,1)!=1)_exit(25);_exit(37);}
 close(fds[1]);U got[16]={0};if(mach_msg(got,0x102,0,sizeof(got),dst,3000,0)||got[5]!=349||got[10]!=0xfeed||got[2]==0||got[3]!=dst||got[7]==0||got[9]!=(17<<16))return 26;
 U ans[7]={18,28,got[2],0,0,350,0xbeef};if(mach_msg_send(ans))return 27;char c=0;if(read(fds[0],&c,1)!=1||c!='K'||waitpid(sub,&status,0)!=sub||status!=(37<<8)||private_value!=137)return 28;close(fds[0]);
 sub=fork();if(sub<0)return 29;if(!sub){__builtin_trap();_exit(91);}if(waitpid(sub,&status,0)!=sub||status!=(125<<8))return 30;
 return 0;}
int main(int argc,char**argv){if(argc>1 && argv[1][0]=='p')return machinery();if(check_registers()||check_registers()||yunx_missing_cell)return 1;
 B addr[16]={16,2};Ref a=SCNetworkReachabilityCreateWithAddress(0,addr),b=SCNetworkReachabilityCreateWithName(0,"localhost");if(!a||!b)return 2;U flags=0;Ref loop=CFRunLoopGetCurrent();struct{long vers;void* i,*retain,*release,*desc;}ctx={0,&notified,0,0,0};if(!SCNetworkReachabilityGetFlags(a,&flags)||flags!=2||!SCNetworkReachabilitySetCallback(b,cb,&ctx)||!SCNetworkReachabilityScheduleWithRunLoop(b,loop,kCFRunLoopDefaultMode)||CFRunLoopRunInMode(kCFRunLoopDefaultMode,0.0,1)!=4||notified!=1||!SCNetworkReachabilityUnscheduleFromRunLoop(b,loop,kCFRunLoopDefaultMode))return 3;
 Ref chain=0,code=0,match=(Ref)1,err=0; if(SecKeychainCopyDefault(&chain)||!chain||CFRetain(chain)!=chain||!SecItemCopyMatching(chain,&match)||match||SecCodeCopySelf(0,&code)||!code||!SecCodeCheckValidity(code,0,0))return 4;
 Ref data=CFDataCreate(0,fixture_der,sizeof(fixture_der)),cert=SecCertificateCreateWithData(0,data),policy=SecPolicyCreateBasicX509(),trust=0;
 if(!cert||!policy||SecTrustCreateWithCertificates(cert,policy,&trust)||!trust)return 5;
 CFRelease(data);CFRelease(cert);CFRelease(policy);
 if(SecTrustEvaluateWithError(trust,&err)||!err||CFErrorGetCode(err)!=-4)return 6;CFRelease(trust);
 CFRelease(err);CFRelease(code);CFRelease(chain);CFRelease(chain);CFRelease(a);CFRelease(b);return 0;}
