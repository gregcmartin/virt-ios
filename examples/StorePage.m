// Display Apple's native StoreKit product sheet for an operator-supplied item ID.
// The app never attempts a purchase, account lookup or browser fallback.
#import <StoreKit/StoreKit.h>
#import <UIKit/UIKit.h>

@interface StorePage : UIViewController <SKStoreProductViewControllerDelegate, SKOverlayDelegate>
@property(nonatomic,strong) SKStoreProductViewController *page;
@property(nonatomic,strong) SKOverlay *overlay;
@property(nonatomic,strong) UILabel *status;
@property(nonatomic,strong) UIButton *showPage;
@end

@implementation StorePage
- (void)loadView {
    self.view=[UIView new];
    self.view.backgroundColor=UIColor.systemBackgroundColor;
    UILabel *title=[UILabel new];
    title.text=@"StoreKit product check";
    title.font=[UIFont preferredFontForTextStyle:UIFontTextStyleTitle2];
    self.status=[UILabel new];
    self.status.numberOfLines=0;
    self.status.text=@"Select a native presentation";
    self.status.textAlignment=NSTextAlignmentCenter;
    self.showPage=[UIButton buttonWithType:UIButtonTypeSystem];
    [self.showPage setTitle:@"Show product" forState:UIControlStateNormal];
    [self.showPage addTarget:self action:@selector(displayProduct) forControlEvents:UIControlEventTouchUpInside];
    UIButton *suggest=[UIButton buttonWithType:UIButtonTypeSystem];
    [suggest setTitle:@"Show recommendation" forState:UIControlStateNormal];
    [suggest addTarget:self action:@selector(recommend) forControlEvents:UIControlEventTouchUpInside];
    UIStackView *stack=[[UIStackView alloc] initWithArrangedSubviews:@[title,self.status,self.showPage,suggest]];
    if (NSBundle.mainBundle.infoDictionary[@"ClipBundle"]) {
        UIButton *clip=[UIButton buttonWithType:UIButtonTypeSystem];
        [clip setTitle:@"Request native App Clip" forState:UIControlStateNormal];
        [clip addTarget:self action:@selector(requestClip) forControlEvents:UIControlEventTouchUpInside];
        [stack addArrangedSubview:clip];
    }
    stack.axis=UILayoutConstraintAxisVertical;
    stack.spacing=20;
    stack.alignment=UIStackViewAlignmentCenter;
    stack.translatesAutoresizingMaskIntoConstraints=NO;
    [self.view addSubview:stack];
    [NSLayoutConstraint activateConstraints:@[
        [stack.centerXAnchor constraintEqualToAnchor:self.view.centerXAnchor],
        [stack.centerYAnchor constraintEqualToAnchor:self.view.centerYAnchor],
        [stack.widthAnchor constraintLessThanOrEqualToAnchor:self.view.widthAnchor multiplier:.92]]];
}
- (void)dismissRecommendation {
    if (self.overlay) {
        [SKOverlay dismissOverlayInScene:self.view.window.windowScene];
        self.overlay.delegate=nil;
        self.overlay=nil;
    }
}
- (void)displayProduct {
    [self dismissRecommendation];
    self.showPage.enabled=NO;
    self.status.text=@"Loading from the App Store";
    NSNumber *item=NSBundle.mainBundle.infoDictionary[@"StoreItem"];
    self.page=[SKStoreProductViewController new];
    self.page.delegate=self;
    [self.page loadProductWithParameters:@{SKStoreProductParameterITunesItemIdentifier:item}
        completionBlock:^(BOOL loaded,NSError *error) {
            self.showPage.enabled=YES;
            if (loaded && !error) {
                self.status.text=@"StoreKit sheet ready for inspection";
                [self presentViewController:self.page animated:YES completion:nil];
            } else {
                NSMutableString *message=[@"Product unavailable" mutableCopy];
                NSError *reason=error;
                for (int i=0;i<4 && reason;i++) {
                    if (![reason isKindOfClass:NSError.class]) break;
                    NSString *domain=reason.domain;
                    if (![domain length] || domain.length>56 ||
                        [domain rangeOfCharacterFromSet:[NSCharacterSet characterSetWithCharactersInString:
                        @"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"].invertedSet].location!=NSNotFound)
                        domain=@"Error";
                    [message appendFormat:@"\n%@ %ld",domain,(long)reason.code];
                    reason=reason.userInfo[NSUnderlyingErrorKey];
                }
                self.status.text=message;
            }
        }];
}
- (void)requestClip {
    [self dismissRecommendation];
    NSURLComponents *link=[NSURLComponents componentsWithString:@"https://appclip.apple.com/id"];
    link.queryItems=@[[NSURLQueryItem queryItemWithName:@"p" value:NSBundle.mainBundle.infoDictionary[@"ClipBundle"]]];
    self.status.text=@"Requesting App Clip";
    [UIApplication.sharedApplication openURL:link.URL options:@{UIApplicationOpenURLOptionUniversalLinksOnly:@YES}
        completionHandler:^(BOOL opened) {
            self.status.text=opened ? @"Native link accepted. Verify the app." : @"No native route for this link";
        }];
}
- (void)recommend {
    [self dismissRecommendation];
    NSString *item=[NSBundle.mainBundle.infoDictionary[@"StoreItem"] stringValue];
    SKOverlayAppConfiguration *config=[[SKOverlayAppConfiguration alloc] initWithAppIdentifier:item
        position:SKOverlayPositionBottomRaised];
    config.userDismissible=YES;
    self.overlay=[[SKOverlay alloc] initWithConfiguration:config];
    self.overlay.delegate=self;
    self.status.text=@"Requesting recommendation";
    [self.overlay presentInScene:self.view.window.windowScene];
}
- (void)storeOverlay:(SKOverlay *)overlay didFailToLoadWithError:(NSError *)error {
    self.status.text=[NSString stringWithFormat:@"Recommendation failed %ld",(long)error.code];
}
- (void)storeOverlay:(SKOverlay *)overlay didFinishPresentation:(SKOverlayTransitionContext *)transition {
    self.status.text=@"Inspect the native recommendation";
}
- (void)productViewControllerDidFinish:(SKStoreProductViewController *)viewController {
    [self dismissViewControllerAnimated:YES completion:nil];
}
@end

@interface Scene : UIResponder <UIWindowSceneDelegate>
@property(nonatomic,strong) UIWindow *window;
@end
@implementation Scene
- (void)scene:(UIScene *)scene willConnectToSession:(UISceneSession *)session options:(UISceneConnectionOptions *)options {
    self.window=[[UIWindow alloc] initWithWindowScene:(UIWindowScene *)scene];
    self.window.rootViewController=[StorePage new];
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
