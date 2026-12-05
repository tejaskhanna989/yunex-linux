extern int calc(unsigned char);
int (*volatile via_front)(unsigned char) = calc;
