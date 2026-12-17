#pragma once
#include <bit>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>

namespace vios {
namespace fs = std::filesystem;
using Bytes = std::span<const unsigned char>;
using std::string;
using std::runtime_error;

inline void require(bool ok, const string &reason) {
    if (!ok) throw runtime_error(reason);
}

// An Apple device tree is a little-endian preorder stream. Property
// lengths exclude alignment padding. Bit 31 carries a flag.
class Tree {
    Bytes input;
    using Properties = std::map<string, Bytes>;
    std::map<string, Properties> nodes;

    Bytes take(size_t n) {
        require(n <= input.size(), "Truncated device tree");
        auto b = input.first(n);
        input = input.subspan(n);
        return b;
    }
    static string text(Bytes bytes) {
        const char *p = reinterpret_cast<const char *>(bytes.data());
        return string(p, strnlen(p, bytes.size()));
    }
    template<class T> static T le(Bytes b) {
        static_assert(std::endian::native == std::endian::little);
        T t;
        require(b.size() >= sizeof(t), "Short device tree integer");
        std::memcpy(&t, b.data(), sizeof(t));
        return t;
    }
    uint32_t word() { return le<uint32_t>(take(4)); }

    void node(const string &parent, unsigned depth) {
        require(depth <= 64 && nodes.size() < 65536, "Device tree limit exceeded");
        auto np = word(), nc = word();
        require(np <= 8192 && nc <= 65536, "Invalid device tree counts");
        Properties props;
        for (uint32_t i=0; i<np; ++i) {
            string key = text(take(32));
            size_t n = word() & 0x7fffffff;
            auto data = take((n+3) & ~size_t(3)).first(n);
            require(props.emplace(key, data).second, "Duplicate property " + key);
        }
        require(props.contains("name"), "Unnamed node");
        auto name = text(props.at("name"));
        require(!name.empty() && name.find('/') == string::npos, "Invalid device tree name");
        auto path = depth ? parent + "/" + name : "";
        require(nodes.emplace(path, std::move(props)).second, "Duplicate node " + path);
        for (uint32_t i=0; i<nc; ++i) node(path, depth+1);
    }
    Bytes property(const string &key, const string &field) const {
        auto found = nodes.find(key);
        require(found != nodes.end() && found->second.contains(field),
                "Missing " + key + "/" + field);
        return found->second.at(field);
    }
public:
    explicit Tree(Bytes b) : input(b) {
        node("", 0);
        require(input.empty(), "Trailing data in device tree");
    }
    string str(const string &key, const string &field) const {
        return text(property(key, field));
    }
    uint64_t reg(const string &key, const string &field, size_t index=0) const {
        auto b = property(key, field);
        require(index < b.size()/8, "Missing 64-bit register " + field);
        return le<uint64_t>(b.subspan(index*8));
    }
};

struct Board {
    string model, soc;
    uint64_t ram, size;
    struct Window { string name; uint64_t base, size; };
    std::vector<Window> io;
    explicit Board(const Tree& dt) {
        model = dt.str("", "model");
        soc = dt.str("/arm-io", "compatible");
        require(model == "iPhone17,1" && soc == "arm-io,t8140" &&
                dt.str("/chosen","firmware-version") == "qemu-sptm",
                "Expected the prepared D93AP / T8140 device tree");
        ram = dt.reg("/chosen","dram-base");
        size = dt.reg("/chosen","dram-size");
        require(size == (8ull << 30) && ram <= UINT64_MAX-size, "Invalid guest DRAM");
        uint64_t base = dt.reg("/arm-io","ranges",1);
        auto span = dt.reg("/arm-io","ranges",2);
        require(!dt.reg("/arm-io","ranges") && base <= UINT64_MAX-span, "Invalid bus range");
        for (string name : {"aic","uart0","qemuport0","qemuport1","qemuport2","qemuport3"}) {
            string path = "/arm-io/" + name;
            auto off = dt.reg(path,"reg"), n = dt.reg(path,"reg",1);
            require(n && off < span && n <= span-off, "Invalid MMIO range " + name);
            auto addr = base + off;
            require(addr+n <= ram || ram+size <= addr, "MMIO overlaps RAM");
            for (auto &w : io)
                require(addr+n <= w.base || w.base+w.size <= addr, "MMIO overlap " + name);
            io.push_back({name,addr,n});
        }
    }
    void show() const {
        std::cout << model << " " << soc << "  " << (size>>30) << " GiB\n" << std::hex;
        std::cout << "dram 0x" << ram << "..0x" << (ram+size-1) << '\n';
        for (auto &w : io)
            std::cout << w.name << " 0x" << w.base << "..0x" << (w.base+w.size-1) << '\n';
        std::cout << std::dec;
    }
};

inline Board readBoard(const fs::path &file) {
    require(fs::is_regular_file(file), "Missing " + file.string() + ". Run scripts/prepare");
    auto n = fs::file_size(file);
    require(n > 0 && n <= (16<<20), "Invalid device tree size");
    std::vector<unsigned char> data(n);
    std::ifstream f(file, std::ios::binary);
    require(bool(f.read(reinterpret_cast<char*>(data.data()), n)), "Could not read device tree");
    return Board(Tree(data));
}
}
