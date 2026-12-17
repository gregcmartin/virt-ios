// iPhoneOS connectivity check. Stop at the TLS handshake. No HTTP, account
// APIs, custom trust settings, or access to the foreground app.
#import <Network/Network.h>
#import <Foundation/Foundation.h>

int main(void) {
    @autoreleasepool {
        NSArray *hosts = @[@"account.apple.com", @"appleid.cdn-apple.com",
                           @"idmsa.apple.com", @"gsa.apple.com", @"apps.apple.com",
                           @"bag.itunes.apple.com", @"fpinit.itunes.apple.com"];
        dispatch_group_t group = dispatch_group_create();
        dispatch_queue_t queue = dispatch_queue_create("org.vios.tls", DISPATCH_QUEUE_SERIAL);
        for (NSString *host in hosts) {
            nw_endpoint_t endpoint = nw_endpoint_create_host(host.UTF8String, "443");
            nw_parameters_t params = nw_parameters_create_secure_tcp(
                NW_PARAMETERS_DEFAULT_CONFIGURATION, NW_PARAMETERS_DEFAULT_CONFIGURATION);
            nw_connection_t conn = nw_connection_create(endpoint, params);
            nw_connection_set_queue(conn, queue);
            dispatch_group_enter(group);
            __block bool done = false;
            nw_connection_set_state_changed_handler(conn, ^(nw_connection_state_t state, nw_error_t error) {
                if (done) return;
                if (state == nw_connection_state_waiting && error) {
                    printf("%s waiting %d %d\n", host.UTF8String, (int)nw_error_get_error_domain(error),
                           nw_error_get_error_code(error));
                    fflush(stdout);
                }
                if (state != nw_connection_state_ready && state != nw_connection_state_failed) return;
                done = true;
                if (state == nw_connection_state_ready) printf("%s ok\n", host.UTF8String);
                else printf("%s error %d %d\n", host.UTF8String,
                            (int)nw_error_get_error_domain(error), nw_error_get_error_code(error));
                fflush(stdout);
                nw_connection_cancel(conn);
                dispatch_group_leave(group);
            });
            nw_connection_start(conn);
        }
        long timedOut = dispatch_group_wait(group, dispatch_time(DISPATCH_TIME_NOW, 20*NSEC_PER_SEC));
        puts(timedOut ? "timeout" : "done");
        fflush(stdout);
    }
    return 0;
}
