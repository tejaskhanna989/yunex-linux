extern int calc(unsigned char);
extern long write(int, const void *, unsigned long);
static int (*volatile run)(unsigned char) = calc;
int main(int argc, char **argv) {
  if (argc != 2 || !argv[1][0])
    return 64;
  int n = run((unsigned char)argv[1][0]);
  char s[] = "value:000\n";
  s[6] = '0' + n / 100;
  s[7] = '0' + n / 10 % 10;
  s[8] = '0' + n % 10;
  if (write(1, s, sizeof(s) - 1) != (long)sizeof(s) - 1)
    return 65;
  return n;
}
