#pragma once
#include <cstdint>
// Private host ABI. fd, when supplied to yx_qchange, is resolved by the
// supervisor, NEVER copied from an application. Returned errors are Darwin's.
struct YxEvent {
  uint64_t ident;
  int16_t filter;
  uint16_t flags;
  uint32_t fflags;
  int64_t data;
  uint64_t udata;
};
static_assert(sizeof(YxEvent) == 32);
extern "C" {
void *yx_qopen();
void yx_qclose(void *);
int yx_qchange(void *, const YxEvent *, int fd);
int yx_qwait(void *, YxEvent *events, int count, int timeout_ms);
int yx_qready(void *);
void yx_qforget(void *, uint64_t guest_fd);
}
