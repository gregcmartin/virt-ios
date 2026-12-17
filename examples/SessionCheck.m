// Synthetic account, loopback service, one-use admission and Keychain-only session storage.
#import <UIKit/UIKit.h>
#import <Security/Security.h>

static NSDictionary *item(void) {
    return @{(__bridge id)kSecClass:(__bridge id)kSecClassGenericPassword,
             (__bridge id)kSecAttrService:@"org.virtios.SessionCheck",
             (__bridge id)kSecAttrAccount:@"local-test"};
}

@interface SessionCheck : UIViewController <NSURLSessionDelegate, NSURLSessionTaskDelegate>
@property(nonatomic,strong) UILabel *status;
@property(nonatomic,strong) UIButton *button;
@end

@implementation SessionCheck
- (void)loadView {
    self.view=[UIView new];
    self.view.backgroundColor=UIColor.systemBackgroundColor;
    UILabel *title=[UILabel new];
    title.text=@"Virt-IOS session check";
    title.font=[UIFont preferredFontForTextStyle:UIFontTextStyleTitle2];
    self.status=[UILabel new];
    self.status.text=@"Checking Keychain";
    self.status.numberOfLines=0;
    self.status.textAlignment=NSTextAlignmentCenter;
    self.button=[UIButton buttonWithType:UIButtonTypeSystem];
    [self.button setTitle:@"Check session" forState:UIControlStateNormal];
    [self.button addTarget:self action:@selector(check) forControlEvents:UIControlEventTouchUpInside];
    UIStackView *stack=[[UIStackView alloc] initWithArrangedSubviews:@[title,self.status,self.button]];
    stack.axis=UILayoutConstraintAxisVertical;
    stack.alignment=UIStackViewAlignmentCenter;
    stack.spacing=24;
    stack.translatesAutoresizingMaskIntoConstraints=NO;
    [self.view addSubview:stack];
    [NSLayoutConstraint activateConstraints:@[
        [stack.centerXAnchor constraintEqualToAnchor:self.view.centerXAnchor],
        [stack.centerYAnchor constraintEqualToAnchor:self.view.centerYAnchor],
        [stack.widthAnchor constraintLessThanOrEqualToAnchor:self.view.widthAnchor multiplier:.9]]];
}

- (void)viewDidAppear:(BOOL)animated {
    [super viewDidAppear:animated];
    [self check];
}

- (void)show:(NSString *)text {
    self.status.text=text;
    self.button.enabled=YES;
}

- (void)check {
    NSMutableDictionary *query=[item() mutableCopy];
    query[(__bridge id)kSecReturnData]=@YES;
    CFTypeRef answer=NULL;
    OSStatus status=SecItemCopyMatching((__bridge CFDictionaryRef)query,&answer);
    NSData *data=CFBridgingRelease(answer);
    if (status==errSecItemNotFound) {
        [self show:@"Signed out"];
        [self.button setTitle:@"Sign in to test service" forState:UIControlStateNormal];
        [self.button removeTarget:self action:@selector(check) forControlEvents:UIControlEventTouchUpInside];
        [self.button addTarget:self action:@selector(login) forControlEvents:UIControlEventTouchUpInside];
    } else if (status!=errSecSuccess || data.length!=64) {
        [self show:[NSString stringWithFormat:@"Keychain read %d",(int)status]];
    } else {
        [self request:@"check" credential:[[NSString alloc] initWithData:data encoding:NSASCIIStringEncoding]];
    }
}

- (void)login {
    [self request:@"login" credential:NSBundle.mainBundle.infoDictionary[@"Grant"]];
}

// Accept only this test service's exact per-run leaf and validate name and dates.
// Trust changes apply to this connection only. Never install a system certificate.
- (void)URLSession:(NSURLSession *)session didReceiveChallenge:(NSURLAuthenticationChallenge *)challenge
 completionHandler:(void (^)(NSURLSessionAuthChallengeDisposition,NSURLCredential *))complete {
    NSURLProtectionSpace *space=challenge.protectionSpace;
    SecTrustRef trust=space.serverTrust;
    NSData *pin=[[NSData alloc] initWithBase64EncodedString:NSBundle.mainBundle.infoDictionary[@"Pin"] options:0];
    if (trust && [space.host isEqual:@"10.0.2.2"] &&
        [space.authenticationMethod isEqual:NSURLAuthenticationMethodServerTrust]) {
        NSArray *certs=CFBridgingRelease(SecTrustCopyCertificateChain(trust));
        if (certs.count==1) {
            NSData *leaf=CFBridgingRelease(SecCertificateCopyData((__bridge SecCertificateRef)certs.firstObject));
            if ([pin isEqualToData:leaf] &&
                SecTrustSetAnchorCertificates(trust,(__bridge CFArrayRef)certs)==errSecSuccess &&
                SecTrustSetAnchorCertificatesOnly(trust,true)==errSecSuccess &&
                SecTrustEvaluateWithError(trust,NULL)) {
                complete(NSURLSessionAuthChallengeUseCredential,[NSURLCredential credentialForTrust:trust]);
                return;
            }
        }
    }
    complete(NSURLSessionAuthChallengeCancelAuthenticationChallenge,nil);
}

- (void)URLSession:(NSURLSession *)session task:(NSURLSessionTask *)task
 willPerformHTTPRedirection:(NSHTTPURLResponse *)response newRequest:(NSURLRequest *)request
 completionHandler:(void (^)(NSURLRequest *))complete {
    complete(nil);
}

- (void)request:(NSString *)action credential:(NSString *)credential {
    if (credential.length!=64 || [credential rangeOfCharacterFromSet:
        [NSCharacterSet characterSetWithCharactersInString:@"0123456789abcdef"].invertedSet].location!=NSNotFound) {
        [self show:@"Invalid test credential"];
        return;
    }
    self.status.text=@"Contacting local service";
    self.button.enabled=NO;
    NSString *url=[NSString stringWithFormat:@"https://10.0.2.2:%@/%@",NSBundle.mainBundle.infoDictionary[@"Port"],action];
    NSMutableURLRequest *request=[NSMutableURLRequest requestWithURL:[NSURL URLWithString:url]];
    request.HTTPMethod=@"POST";
    request.timeoutInterval=45;
    [request setValue:[@"Bearer " stringByAppendingString:credential] forHTTPHeaderField:@"Authorization"];
    NSURLSessionConfiguration *config=NSURLSessionConfiguration.ephemeralSessionConfiguration;
    config.URLCache=nil;
    config.HTTPShouldSetCookies=NO;
    NSURLSession *client=[NSURLSession sessionWithConfiguration:config delegate:self delegateQueue:NSOperationQueue.mainQueue];
    [[client dataTaskWithRequest:request completionHandler:^(NSData *body, NSURLResponse *response, NSError *error) {
        if (error) {
            [self show:[NSString stringWithFormat:@"Network error %ld",(long)error.code]];
            return;
        }
        NSInteger code=[(NSHTTPURLResponse *)response statusCode];
        NSDictionary *result=body.length ? [NSJSONSerialization JSONObjectWithData:body options:0 error:nil] : nil;
        if (![result isKindOfClass:NSDictionary.class]) {
            [self show:@"Malformed response"];
            return;
        }
        if (code==201 && [action isEqual:@"login"] && [result[@"session"] isKindOfClass:NSString.class] &&
            [result[@"session"] length]==64 && [result[@"session"] canBeConvertedToEncoding:NSASCIIStringEncoding]) {
            NSMutableDictionary *fields=[item() mutableCopy];
            fields[(__bridge id)kSecAttrAccessible]=(__bridge id)kSecAttrAccessibleWhenUnlockedThisDeviceOnly;
            fields[(__bridge id)kSecValueData]=[result[@"session"] dataUsingEncoding:NSASCIIStringEncoding];
            OSStatus status=SecItemAdd((__bridge CFDictionaryRef)fields,NULL);
            if (status!=errSecSuccess) {
                [self show:[NSString stringWithFormat:@"Keychain write %d",(int)status]];
                return;
            }
            [self.button setTitle:@"Check session" forState:UIControlStateNormal];
            [self.button removeTarget:self action:@selector(login) forControlEvents:UIControlEventTouchUpInside];
            [self.button addTarget:self action:@selector(check) forControlEvents:UIControlEventTouchUpInside];
            [self check];
        } else if (code==200 && [action isEqual:@"check"] && [result[@"visit"] isKindOfClass:NSNumber.class] &&
                   [result[@"visit"] integerValue]>0) {
            [self show:[NSString stringWithFormat:@"Authenticated visit %@",result[@"visit"]]];
        } else if (code==401 && [action isEqual:@"check"] && [result[@"revoked"] isEqual:@YES]) {
            OSStatus status=SecItemDelete((__bridge CFDictionaryRef)item());
            [self show:status==errSecSuccess ? @"Session revoked" : @"Keychain cleanup failed"];
        } else {
            [self show:[NSString stringWithFormat:@"Service rejected request %ld",(long)code]];
        }
    }] resume];
    [client finishTasksAndInvalidate];
}
@end

@interface Scene : UIResponder <UIWindowSceneDelegate>
@property(nonatomic,strong) UIWindow *window;
@end
@implementation Scene
- (void)scene:(UIScene *)scene willConnectToSession:(UISceneSession *)session options:(UISceneConnectionOptions *)options {
    self.window=[[UIWindow alloc] initWithWindowScene:(UIWindowScene *)scene];
    self.window.rootViewController=[SessionCheck new];
    [self.window makeKeyAndVisible];
}
@end
@interface App : UIResponder <UIApplicationDelegate>
@end
@implementation App
@end
int main(int argc,char **argv) {
    @autoreleasepool { return UIApplicationMain(argc,argv,nil,NSStringFromClass(App.class)); }
}
