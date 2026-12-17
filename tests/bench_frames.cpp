// Compare a fresh CLI grab with an established stream. Use the isolated test
// socket supplied by bench_viewer.py. Never save a frame to disk on the Mac.
#include "frames.hpp"
#include <chrono>
#include <cstdio>
#include <iostream>
#include <filesystem>
#include <cstdlib>
#include <string>

bool grab(Frame &f) {
    auto *pipe = popen("./virt-ios phone shot -","r");
    if (!pipe) return false;
    std::vector<unsigned char> data;
    unsigned char chunk[65536];
    while (auto n=std::fread(chunk,1,sizeof(chunk),pipe))
        data.insert(data.end(),chunk,chunk+n);
    if (pclose(pipe) || data.empty()) return false;
    png_image p{};
    p.version=PNG_IMAGE_VERSION;
    if (!png_image_begin_read_from_memory(&p,data.data(),data.size())) return false;
    p.format=PNG_FORMAT_RGBA;
    f.w=p.width; f.h=p.height;
    f.pixels.resize(PNG_IMAGE_SIZE(p));
    bool ok=png_image_finish_read(&p,nullptr,f.pixels.data(),0,nullptr);
    png_image_free(&p);
    return ok;
}

int main(int argc, char **argv) {
    if (argc!=2 || !std::filesystem::is_regular_file(".fixture-only") ||
        std::filesystem::exists(".work")) return 2;
    std::signal(SIGPIPE,SIG_IGN);
    bool changing = std::string(argv[1])=="changing";
    Frame a,b;
    if (!grab(a) || !grab(b) || a.w!=860 || a.h!=1864 ||
        (a.pixels==b.pixels)==changing) return 2;
    Frames stream;
    // Alternate blocks of two so each path sees the same sequence. Exclude
    // one warmup pair per path from steady-state timing. No SDL pacing.
    for (int i=0; i<=12; ++i) {
        for (int phase=0; phase<2; ++phase) {
            bool fast = (i+phase)%2;
            for (int j=0; j<2; ++j) {
                Frame f;
                auto start=std::chrono::steady_clock::now();
                if (!(fast?stream.fetch(f):grab(f))) return 3;
                double ms=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count();
                const bool duplicate=fast && !changing && (i || j);
                if (duplicate ? !f.pixels.empty() : f.pixels!=(j?b:a).pixels) return 4;
                if (i) std::cout<<(fast?"stream ":"cli ")<<ms<<"\n";
            }
        }
    }
    if (changing) {
        for (int i=0; i<12; ++i) {
            for (int phase=0; phase<2; ++phase) {
                bool fast=(i+phase)%2;
                auto start=std::chrono::steady_clock::now();
                if (!(fast ? stream.gesture("tap 0.250000 0.750000")
                           : std::system("./virt-ios phone tap 0.250000 0.750000")==0)) return 5;
                double ms=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count();
                std::cout<<(fast?"fast-tap ":"cli-tap ")<<ms<<"\n";
            }
        }
    }
}
