// A real iPhoneOS executable. All of this runs in the guest.
#import <Foundation/Foundation.h>
#include <arm_neon.h>
#include <sys/utsname.h>
#include <unistd.h>
#include <cstdio>
#include <cstring>

__attribute__((noinline)) unsigned sumSquares(uint32x4_t values) {
    return vaddvq_u32(vmulq_u32(values, values));
}

int main() {
    @autoreleasepool {
        utsname u{};
        if (uname(&u)) return 1;
        NSDictionary *v = [NSDictionary dictionaryWithContentsOfFile:
            @"/System/Library/CoreServices/SystemVersion.plist"];
        if (!v) return 2;
        uint32x4_t values = {1, 2, 3, 4};
        unsigned checksum = sumSquares(values);
        printf("VIOS_PROBE machine=%s kernel=%s version=%s build=%s image=%s page=%d neon=%u\n",
               u.machine, u.release, [v[@"ProductVersion"] UTF8String],
               [v[@"ProductBuildVersion"] UTF8String], [v[@"ReleaseType"] UTF8String],
               getpagesize(), checksum);
        return checksum == 30 && !strcmp(u.machine, "iPhone17,1")
            && [v[@"ProductBuildVersion"] isEqualToString:@"24B156"] ? 0 : 3;
    }
}
