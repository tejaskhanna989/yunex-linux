static int multiplier = 7;
static int *volatile factor = &multiplier;
int calc(unsigned char c) { return (*factor * (int)c + 9) & 127; }
