// Guest buffers are copied by the checked VM reader. Only host-owned copies
// reach GL. Render into an RGBA FBO on the same X display as the client; return
// top-down premultiplied BGRA for composition with its Cairo text and curves.
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <X11/Xlib.h>
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <new>
#include <vector>
namespace {
struct Device {
  Display *x = nullptr;
  EGLDisplay d = EGL_NO_DISPLAY;
  EGLSurface s = EGL_NO_SURFACE;
  EGLContext c = EGL_NO_CONTEXT;
  GLuint prog = 0, tex[2]{}, fbo = 0;
  char name[192]{};
  bool current() { return eglMakeCurrent(d, s, s, c); }
  ~Device() {
    if (d != EGL_NO_DISPLAY) {
      if (c != EGL_NO_CONTEXT) {
        eglMakeCurrent(d, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        eglDestroyContext(d, c);
      }
      if (s != EGL_NO_SURFACE)
        eglDestroySurface(d, s);
      eglTerminate(d);
    }
    if (x)
      XCloseDisplay(x);
  }
  GLuint shader(GLenum kind, const char *src) {
    auto q = glCreateShader(kind);
    glShaderSource(q, 1, &src, nullptr);
    glCompileShader(q);
    GLint ok = 0;
    glGetShaderiv(q, GL_COMPILE_STATUS, &ok);
    if (!ok) {
      glDeleteShader(q);
      return 0;
    }
    return q;
  }
  bool open() {
    x = XOpenDisplay(nullptr);
    if (!x)
      return false;
    d = eglGetPlatformDisplay(EGL_PLATFORM_X11_KHR, x, nullptr);
    EGLint major, minor;
    if (d == EGL_NO_DISPLAY || !eglInitialize(d, &major, &minor) ||
        !eglBindAPI(EGL_OPENGL_ES_API))
      return false;
    const EGLint cfg[] = {EGL_RENDERABLE_TYPE,
                          EGL_OPENGL_ES2_BIT,
                          EGL_SURFACE_TYPE,
                          EGL_PBUFFER_BIT,
                          EGL_RED_SIZE,
                          8,
                          EGL_GREEN_SIZE,
                          8,
                          EGL_BLUE_SIZE,
                          8,
                          EGL_NONE};
    EGLConfig config;
    EGLint count = 0;
    if (!eglChooseConfig(d, cfg, &config, 1, &count) || count != 1)
      return false;
    const EGLint pb[] = {EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE},
                 es[] = {EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE};
    s = eglCreatePbufferSurface(d, config, pb);
    c = eglCreateContext(d, config, EGL_NO_CONTEXT, es);
    if (s == EGL_NO_SURFACE || c == EGL_NO_CONTEXT || !current())
      return false;
    GLuint
        vs = shader(GL_VERTEX_SHADER,
                    "attribute vec2 pt; varying highp vec2 uv; void "
                    "main(){uv=pt*.5+.5; gl_Position=vec4(pt,0.,1.);}"),
        fs = shader(
            GL_FRAGMENT_SHADER,
            "precision highp float; varying highp vec2 uv; uniform sampler2D "
            "image; void main(){gl_FragColor=texture2D(image,uv).bgra;}");
    if (!vs || !fs)
      return false;
    prog = glCreateProgram();
    glAttachShader(prog, vs);
    glAttachShader(prog, fs);
    glBindAttribLocation(prog, 0, "pt");
    glLinkProgram(prog);
    glDeleteShader(vs);
    glDeleteShader(fs);
    GLint ok;
    glGetProgramiv(prog, GL_LINK_STATUS, &ok);
    if (!ok)
      return false;
    glGenTextures(2, tex);
    glGenFramebuffers(1, &fbo);
    for (auto t : tex) {
      glBindTexture(GL_TEXTURE_2D, t);
      for (auto v : {GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER,
                     GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T})
        glTexParameteri(GL_TEXTURE_2D, v,
                        v == GL_TEXTURE_MIN_FILTER || v == GL_TEXTURE_MAG_FILTER
                            ? GL_NEAREST
                            : GL_CLAMP_TO_EDGE);
    }
    const auto *r = glGetString(GL_RENDERER);
    if (!r)
      return false;
    snprintf(name, sizeof name, "EGL %d.%d X11 / GLES / %.128s", major, minor,
             reinterpret_cast<const char *>(r));
    return glGetError() == GL_NO_ERROR;
  }
};
} // namespace
extern "C" void *yx_egl_open(char *info, size_t n) {
  if (!info || n < 2)
    return nullptr;
  auto *p = new (std::nothrow) Device;
  if (!p)
    return nullptr;
  if (!p->open()) {
    snprintf(info, n, "EGL X11 setup failed");
    delete p;
    return nullptr;
  }
  snprintf(info, n, "%s", p->name);
  return p;
}
extern "C" void yx_egl_close(void *p) { delete static_cast<Device *>(p); }
extern "C" size_t yx_surface_extent(uint32_t w, uint32_t h, size_t stride) {
  if (!w || !h || w > 2048 || h > 2048 || stride < size_t(w) * 4 ||
      stride > 16384 || stride % 4 || stride * h > (16u << 20))
    return 0;
  return stride * h;
}
extern "C" int yx_surface_draw(void *ctx, const uint8_t *src, size_t n,
                               uint32_t w, uint32_t h, size_t pitch,
                               uint8_t *out, size_t cap, uint32_t dw,
                               uint32_t dh) {
  auto extent = yx_surface_extent(w, h, pitch),
       outsize = yx_surface_extent(dw, dh, size_t(dw) * 4);
  if (!src || !out || !extent || !outsize || n < extent || cap < outsize)
    return -1;
  auto *p = static_cast<Device *>(ctx);
  if (!p) {
    for (uint32_t y = 0; y < dh; y++)
      for (uint32_t x = 0; x < dw; x++)
        memcpy(out + 4 * (y * dw + x),
               src + ((2 * y + 1) * h / (2 * dh)) * pitch +
                   4 * ((2 * x + 1) * w / (2 * dw)),
               4);
    return 0;
  }
  if (!p->current())
    return -2;
  try {
    std::vector<uint8_t> tight;
    if (pitch != size_t(w) * 4) {
      tight.resize(size_t(w) * h * 4);
      for (uint32_t y = 0; y < h; y++)
        memcpy(tight.data() + size_t(y) * w * 4, src + y * pitch, w * 4);
      src = tight.data();
    }
    glBindTexture(GL_TEXTURE_2D, p->tex[1]);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, dw, dh, 0, GL_RGBA,
                 GL_UNSIGNED_BYTE, nullptr);
    glBindFramebuffer(GL_FRAMEBUFFER, p->fbo);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D,
                           p->tex[1], 0);
    if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE)
      return -3;
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, p->tex[0]);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE,
                 src);
    glUseProgram(p->prog);
    glUniform1i(glGetUniformLocation(p->prog, "image"), 0);
    glDisable(GL_DITHER);
    glViewport(0, 0, dw, dh);
    const GLfloat quad[] = {-1, -1, 1, -1, -1, 1, 1, 1};
    glEnableVertexAttribArray(0);
    glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, quad);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
    glDisableVertexAttribArray(0);
    glReadPixels(0, 0, dw, dh, GL_RGBA, GL_UNSIGNED_BYTE, out);
    if (glGetError() != GL_NO_ERROR)
      return -4;
    for (size_t i = 0; i < outsize; i += 4)
      std::swap(out[i], out[i + 2]);
    return 1;
  } catch (const std::bad_alloc &) {
    return -5;
  }
}
// Query only the root dimensions on the user's own selected display. This
// does not create or count a top-level client. No Wayland globals are assumed.
extern "C" int yx_screen_size(int *wh) {
  if (!wh)
    return 0;
  Display *x = XOpenDisplay(nullptr);
  if (!x)
    return 0;
  int sc = DefaultScreen(x);
  wh[0] = DisplayWidth(x, sc);
  wh[1] = DisplayHeight(x, sc);
  XCloseDisplay(x);
  return wh[0] > 0 && wh[1] > 0;
}
