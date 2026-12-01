/* A confined Mach-O plug-in. The test closes/reopens two handles and checks
   the module state survived; it also probes the scope of an imported name. */
extern int getpid(void);
static unsigned loads, calls;
__attribute__((constructor)) static void load(void) { loads += getpid() > 0; }
unsigned metric_step(void) { return loads * 100 + ++calls; }
