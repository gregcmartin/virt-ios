#include "board.hpp"
#include <cerrno>
#include <chrono>
#include <csignal>
#include <poll.h>
#include <sys/wait.h>
#include <unistd.h>

namespace vios {
using Args = std::vector<string>;
const fs::path root = fs::current_path();
const fs::path pro = root / ".work/pro";
const fs::path fw = pro / "firmware";

[[noreturn]] void execute(Args args) {
    std::vector<char*> v;
    for (auto& s: args) v.push_back(s.data());
    v.push_back(nullptr);
    execvp(v[0], v.data());
    perror(v[0]);
    _exit(127);
}

struct TemporaryImage {
    fs::path dir;
    TemporaryImage() {
        string t = (pro / "run.XXXXXX").string();
        require(mkdtemp(t.data()) != nullptr, "Cannot create guest staging folder");
        dir = t;
    }
    ~TemporaryImage() {
        // Never traverse a mounted guest filesystem during cleanup.
        std::error_code ec;
        for (auto name : {"hashes","run.tc","run.dmg","mnt"}) fs::remove(dir/name, ec);
        fs::remove(dir, ec);
    }
};

Args machine(const fs::path &disk, const fs::path &tc, bool interactive) {
    fs::path qemu = root/".work/darwin-vm/qemu-sptm/build/qemu-system-aarch64";
    for (auto &p : {qemu,fw/"bootkc",fw/"sptm",fw/"txm",fw/"dtree",fs::path(disk),fs::path(tc)})
        require(fs::is_regular_file(p) && fs::file_size(p), "Missing " + p.string());
    return {qemu,"-M","darwin","-accel","tcg","-m","8G","-nic","none",
            "-bootkc",fw/"bootkc","-dtree",fw/"dtree","-sptm",fw/"sptm","-txm",fw/"txm",
            "-ramdisk",disk,"-tc",tc,"-args","rd=md0 serial=3 -v -noprogress wdt=-1 wlan-olyhal-abort",
            "-display","none","-monitor","none","-serial",interactive?"mon:stdio":"stdio"};
}

struct Guest {
    pid_t pid;
    int input, output;
    explicit Guest(const Args &args) {
        int to[2], from[2];
        require(pipe(to)==0 && pipe(from)==0, "Cannot allocate serial pipes");
        pid = fork();
        require(pid >= 0, "Cannot fork QEMU");
        if (pid==0) {
            dup2(to[0],0); dup2(from[1],1); dup2(from[1],2);
            for (int fd : {to[0],to[1],from[0],from[1]}) close(fd);
            execute(args);
        }
        close(to[0]); close(from[1]);
        input = to[1]; output = from[0];
    }
    Guest(const Guest&) = delete;
    ~Guest() {
        close(input);
        kill(pid,SIGTERM);
        for (int i=0;i<100;++i) {
            if (waitpid(pid,nullptr,WNOHANG)==pid) { close(output); return; }
            usleep(10000);
        }
        kill(pid,SIGKILL);
        while (waitpid(pid,nullptr,0)<0 && errno==EINTR) {}
        close(output);
    }
    int run(bool probe) {
        using namespace std::chrono;
        const auto timeout = steady_clock::now()+seconds(120);
        fs::path path = pro / ("serial-"+std::to_string(pid)+".log");
        std::ofstream log(path);
        require(log.good(), "Cannot record serial output");
        std::cerr << "Guest UART log " << path << '\n';
        bool started=false;
        string buf;
        signal(SIGPIPE,SIG_IGN);
        while (steady_clock::now()<timeout) {
            pollfd p{output,POLLIN,0};
            int r=poll(&p,1,500);
            if (r<0 && errno==EINTR) continue;
            require(r>=0, "UART poll failed");
            if (!r) continue;
            char chunk[8192];
            auto n=read(output,chunk,sizeof(chunk));
            if (n<0 && errno==EINTR) continue;
            require(n>0, "QEMU stopped before guest program finished. Check UART log");
            log.write(chunk,n).flush();
            if (started) std::cout.write(chunk,n).flush();
            buf.append(chunk,n);
            if (!started && buf.find("bash-5.3#")!=string::npos) {
                const string cmd="/bin/vios-program; printf '\\nVIOS_EXIT=%d\\n' $?\r";
                require(write(input,cmd.data(),cmd.size())==ssize_t(cmd.size()), "Serial write failed");
                buf.clear(); started=true;
            }
            if (started) {
                auto marker=buf.find("\nVIOS_EXIT=");
                if (marker!=string::npos) {
                    auto start=marker+11;
                    auto end=buf.find_first_of("\r\n",start);
                    if (end!=string::npos) {
                        int status=std::stoi(buf.substr(start,end-start));
                        if (probe) {
                            require(buf.find("VIOS_PROBE machine=iPhone17,1")!=string::npos &&
                                buf.find("version=27.2.1 build=24B156 image=Restore")!=string::npos &&
                                buf.find("neon=30")!=string::npos, "Guest probe failed");
                        }
                        return status;
                    }
                }
            }
            if (buf.size()>1024*1024) buf.erase(0,buf.size()-65536);
        }
        throw runtime_error("Timed out waiting for guest. Check UART log");
    }
};

int runImage(const fs::path& file, bool probe) {
    TemporaryImage image;
    pid_t child = fork();
    require(child>=0,"Could not start guest preparation");
    if (!child) execute({"scripts/stage",fs::absolute(file),image.dir});
    int status=0;
    while (waitpid(child,&status,0)<0) if (errno!=EINTR) throw runtime_error("Wait failed");
    require(WIFEXITED(status) && !WEXITSTATUS(status), "Cannot stage guest executable");
    Guest q(machine(image.dir/"run.dmg",image.dir/"run.tc",false));
    return q.run(probe);
}
}

int main(int argc, char** argv) try {
    using namespace vios;
    string cmd=argc>1?argv[1]:"help";
    if (cmd=="device") {
        Args args={"python3","scripts/device.py"};
        args.insert(args.end(),argv+2,argv+argc);
        execute(args);
    }
    if (cmd=="view" && (argc==2 || (argc==3 && string(argv[2])=="--private"))) {
        if (!fs::is_regular_file("build/viewer")) {
            Args init={"scripts/open-viewer"};
            if (argc==3) init.push_back("--private");
            execute(init);
        }
        fs::create_directories(".work");
        Args args={"python3","scripts/channel.py"};
        if (argc==3) args.push_back("--private");
        execute(args);
    }
    if (cmd=="inspect" || cmd=="install" || cmd=="phone") {
        Args a={"python3","scripts/phone.py"};
        a.insert(a.end(),argv+1,argv+argc);
        execute(a);
    }
    if (cmd=="board" && argc<=3) {
        readBoard(argc==3?fs::path(argv[2]):fw/"dtree").show();
    } else if (cmd=="console" && argc==2) {
        readBoard(fw/"dtree");
        execute(machine(pro/"console.dmg",fw/"ramdisk.tc",true));
    } else if ((cmd=="probe" && argc==2) || (cmd=="run" && argc==3)) {
        readBoard(fw/"dtree");
#ifdef __linux__
        require(cmd=="probe","Stage iPhoneOS executables on the Mac, then use scripts/test-linux-board");
        Guest q(machine(pro/"probe/run.dmg",pro/"probe/run.tc",false));
        return q.run(true);
#else
        return runImage(cmd=="probe"?"build/Probe":argv[2], cmd=="probe");
#endif
    } else {
        std::cerr << "Run from the Virt-IOS project root.\n"
          "  ./virt-ios device list | device NAME --help\n"
          "  ./virt-ios board [dtree] | console | probe | run <iPhoneOS CLI>\n"
          "  ./virt-ios inspect <ipa> | install <ipa>\n"
          "  ./virt-ios view [--private] | phone {status|battery|clock-status|sync-clock|start|start-usb|stop|shot|tap|swipe|home|key|launch|tree|ocr|foreground|store-status|store-install IPA|verify-app|verify-store|session-bind|session-check} [args]\n";
        return cmd=="help" || cmd=="--help" ? 0 : 2;
    }
    return 0;
} catch (const std::exception& e) {
    std::cerr << "virt-ios: " << e.what() << '\n';
    return 1;
}
