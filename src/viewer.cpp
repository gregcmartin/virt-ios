// Display only frames produced by the guest. SDL input coordinates are normalized
// before transport so a HiDPI drawable and the phone can have different scales.
#include <SDL.h>
#include "frames.hpp"
#include <condition_variable>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>
#include <sys/file.h>
#include <fcntl.h>
#include <csignal>

namespace {
using namespace std::chrono_literals;
std::string position(int x,int y,int w,int h) {
    auto norm=[](int a,int n){
        return std::to_string(std::clamp(double(a)/std::max(1,n-1),0.,1.));
    };
    return " "+norm(x,w)+" "+norm(y,h);
}

bool sendText(const std::string& text) {
    // Keep the local operator's keyboard input out of process arguments.
    FILE* stream=popen("./virt-ios phone keyboard", "w");
    if (!stream) return false;
    const bool ok=std::fwrite(text.data(),1,text.size(),stream)==text.size();
    return pclose(stream)==0 && ok;
}
}

int main(int argc, char** argv) {
    bool privacy=argc==2 && std::string(argv[1])=="--private";
    const char *state=std::getenv("VIRT_IOS_STATE");
    const auto lockPath=std::string(state?state:".work")+"/display.lock";
    const int fd=open(lockPath.c_str(),O_CREAT|O_RDWR|O_CLOEXEC,0600);
    if (fd<0 || flock(fd,(privacy?LOCK_EX:LOCK_SH)|LOCK_NB)) {
        std::cerr<<"Display busy. Close other viewers and finish any active MCP operation.\n";
        return 1;
    }
    std::signal(SIGPIPE,SIG_IGN);
    Frames frames;
    Frame first;
    if (!frames.fetch(first)) {
        std::cerr<<"No guest frame. Check ./virt-ios phone status\n";
        return 1;
    }
    if (SDL_Init(SDL_INIT_VIDEO)) { std::cerr<<SDL_GetError()<<'\n'; return 1; }
    SDL_Rect bounds{};
    SDL_GetDisplayUsableBounds(0,&bounds);
    int h=std::max(300,std::min(932,bounds.h-60));
    int w=int(h*double(first.w)/first.h);
    auto window=SDL_CreateWindow(privacy?"Virt-IOS  /  Private input    •    Local MCP paused":
                                 "Virt-IOS  /  iOS    •    Esc for Home",SDL_WINDOWPOS_CENTERED,
                                 SDL_WINDOWPOS_CENTERED,w,h,SDL_WINDOW_ALLOW_HIGHDPI);
    auto renderer=window?SDL_CreateRenderer(window,-1,0):nullptr;
    if (!renderer) { std::cerr<<SDL_GetError()<<'\n'; SDL_Quit(); return 1; }
    SDL_Texture *texture=nullptr;
    unsigned tw=0,th=0;
    auto present=[&](Frame &f) {
        if (f.w!=tw || f.h!=th) {
            if (texture) SDL_DestroyTexture(texture);
            tw=f.w; th=f.h;
            texture=SDL_CreateTexture(renderer,SDL_PIXELFORMAT_RGBA32,SDL_TEXTUREACCESS_STREAMING,tw,th);
            w=int(h*double(tw)/th);
            SDL_SetWindowSize(window,w,h);
        }
        SDL_UpdateTexture(texture,nullptr,f.pixels.data(),tw*4);
        SDL_RenderCopy(renderer,texture,nullptr,nullptr);
        SDL_RenderPresent(renderer);
    };
    present(first);
    SDL_StartTextInput();
    std::mutex mutex;
    std::condition_variable wake;
    Frame next;
    std::deque<std::string> events;
    std::atomic<bool> done=false, offline=false;
    std::thread worker([&] {
        unsigned idle=0;
        while (!done) {
            std::deque<std::string> batch;
            { std::lock_guard lock(mutex); batch.swap(events); }
            // Text stays on a separate stdin-only path. Never retry an
            // input if the connection drops before the acknowledgement.
            for (auto &cmd: batch) {
                if (done) return;
                if (cmd.starts_with("text ")) {
                    if (!sendText(cmd.substr(5))) std::cerr<<"Keyboard input failed\n";
                    continue;
                }
                if (!frames.gesture(cmd)) {
                    std::cerr<<"Input unconfirmed. Check the guest before trying again.\n";
                    offline=true; done=true; return;
                }
            }
            Frame frame;
            if (!frames.fetch(frame)) { offline=true; done=true; break; }
            std::unique_lock lock(mutex);
            if (!frame.pixels.empty()) {
                idle=0;
                next=std::move(frame);
            } else if (!batch.empty()) idle=0;
            else idle=std::min(idle+1,12u);
            // Bound idle screen dumps. Queued input wakes the worker immediately.
            wake.wait_for(lock,idle>=12 ? 140ms : 30ms,[&] { return done || !events.empty(); });
        }
    });
    int x=-1,y=-1;
    while (!done) {
        SDL_Event e;
        if (SDL_WaitEventTimeout(&e,16)) {
            std::string cmd;
            if (e.type==SDL_QUIT) done=true;
            if (e.type==SDL_MOUSEBUTTONDOWN) { x=e.button.x; y=e.button.y; }
            if (e.type==SDL_MOUSEBUTTONUP && x>=0) {
                if (e.button.button!=SDL_BUTTON_LEFT) cmd="home";
                else if (std::hypot(x-e.button.x,y-e.button.y)<5) cmd="tap"+position(x,y,w,h);
                else cmd="swipe"+position(x,y,w,h)+position(e.button.x,e.button.y,w,h);
                x=-1;
            }
            if (e.type==SDL_KEYDOWN) {
                auto k=e.key.keysym.sym;
                if (k==SDLK_ESCAPE) cmd="home";
                else if (k==SDLK_RETURN) cmd="text \r";
                else if (k==SDLK_BACKSPACE) cmd="text \b";
                else if (k==SDLK_TAB) cmd="text \t";
            }
            if (e.type==SDL_TEXTINPUT) cmd="text "+std::string(e.text.text);
            if (!cmd.empty()) {
                std::lock_guard lock(mutex);
                if (cmd.starts_with("text ") && !events.empty() && events.back().starts_with("text ")
                    && events.back().size()+cmd.size()<120) events.back()+=cmd.substr(5);
                else events.push_back(cmd);
                wake.notify_one();
            }
        }
        Frame f;
        { std::lock_guard lock(mutex); std::swap(f,next); }
        if (!f.pixels.empty()) present(f);
    }
    wake.notify_one();
    worker.join();
    SDL_DestroyTexture(texture); SDL_DestroyRenderer(renderer);
    SDL_DestroyWindow(window); SDL_Quit();
    return offline?1:0;
}
