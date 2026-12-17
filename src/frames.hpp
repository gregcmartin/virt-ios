#pragma once

#include <arpa/inet.h>
#include <cerrno>
#include <csignal>
#include <cstdint>
#include <fcntl.h>
#include <png.h>
#include <spawn.h>
#include <string>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>
#include <vector>

extern char **environ;

struct Frame {
    unsigned w{},h{};
    std::vector<unsigned char> pixels;
};

// One connection per viewer. Request the latest frame only when ready for it.
// Never retry a command on a lost connection or reuse pixels across sessions.
class Frames {
    int fd = -1;
    pid_t child = -1;
    bool received = false;
    std::vector<unsigned char> buf;

    bool readAll(void *dest, size_t count) {
        auto *p = static_cast<unsigned char *>(dest);
        while (count) {
            auto n = read(fd,p,count);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) return false;
            p += n;
            count -= size_t(n);
        }
        return true;
    }

public:
    Frames() {
        int ends[2];
        if (socketpair(AF_UNIX,SOCK_STREAM,0,ends)) return;
        // The input helpers spawned by the viewer must not inherit this fd.
        timeval timeout{20,0};
        if (fcntl(ends[0], F_SETFD, FD_CLOEXEC) < 0 ||
            setsockopt(ends[0],SOL_SOCKET,SO_RCVTIMEO,&timeout,sizeof(timeout))) {
            close(ends[0]); close(ends[1]); return;
        }
        posix_spawn_file_actions_t actions;
        if (posix_spawn_file_actions_init(&actions)) {
            close(ends[0]); close(ends[1]); return;
        }
        char command[] = "scripts/view-stream";
        char *args[] = {command,nullptr};
        if (posix_spawn_file_actions_addclose(&actions,ends[0]) ||
            posix_spawn_file_actions_adddup2(&actions,ends[1],STDIN_FILENO) ||
            posix_spawn_file_actions_adddup2(&actions,ends[1],STDOUT_FILENO) ||
            posix_spawn_file_actions_addclose(&actions,ends[1]) ||
            posix_spawn(&child,command,&actions,nullptr,args,environ)) {
            child = -1;
            close(ends[0]);
        } else fd = ends[0];
        posix_spawn_file_actions_destroy(&actions);
        close(ends[1]);
    }

    Frames(const Frames &) = delete;
    Frames &operator=(const Frames &) = delete;
    ~Frames() {
        if (fd>=0) close(fd);
        if (child>0) {
            // Also handle a helper blocked on an unresponsive QMP connection.
            if (waitpid(child,nullptr,WNOHANG)==0) {
                kill(child,SIGTERM);
                while (waitpid(child,nullptr,0)<0 && errno==EINTR) {}
            }
        }
    }

    bool gesture(const std::string &command) {
        if (!received || command.size()>62 || command.find('\n')!=std::string::npos) return false;
        const auto line=command+"\n";
        char ack[3];
        return write(fd,line.data(),line.size())==ssize_t(line.size()) &&
               readAll(ack,sizeof(ack)) && std::string(ack,sizeof(ack))=="OK\n";
    }

    bool fetch(Frame &f) {
        uint32_t wire;
        if (fd<0 || write(fd,"frame\n",6)!=6 || !readAll(&wire,sizeof(wire))) return false;
        auto n=ntohl(wire);
        if (!n) {
            f.pixels.clear();
            return received;
        }
        if (n>32u*1024*1024) return false;
        buf.resize(n);
        if (!readAll(buf.data(),n)) return false;
        png_image p{};
        p.version=PNG_IMAGE_VERSION;
        if (!png_image_begin_read_from_memory(&p,buf.data(),buf.size())) return false;
        if (p.width>4096 || p.height>4096) { png_image_free(&p); return false; }
        p.format=PNG_FORMAT_RGBA;
        f.w=p.width; f.h=p.height;
        f.pixels.resize(PNG_IMAGE_SIZE(p));
        received=png_image_finish_read(&p,nullptr,f.pixels.data(),0,nullptr);
        png_image_free(&p);
        return received;
    }
};
