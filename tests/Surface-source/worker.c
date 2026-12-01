typedef unsigned long U;typedef signed long L;extern L read(int,void*,U),write(int,const void*,U);extern int getpid(void),getppid(void);
extern unsigned bootstrap_port;extern int bootstrap_look_up(unsigned,const char*,unsigned*),mach_msg_send(void*);
int main(void){unsigned char b[2];if(getpid()==getppid()||read(0,b,2)!=2)return 4;unsigned char x=(unsigned char)(b[0]*3+b[1]);unsigned port=0;if(bootstrap_look_up(bootstrap_port,"org.yunex.conformance.reply",&port))return 8;
 unsigned msg[7]={19,28,port,0,0,4141,x};if(mach_msg_send(msg))return 9;
 if(write(1,&x,1)!=1)return 5;return 7;}
