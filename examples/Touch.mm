#import <UIKit/UIKit.h>
#include <sys/utsname.h>

@interface Counter : UIViewController
@property(nonatomic, strong) UILabel *count;
@property(nonatomic) NSInteger taps;
@end
@implementation Counter
- (void)loadView {
    self.view = [UIView new];
    self.view.backgroundColor = [UIColor colorWithRed:.045 green:.085 blue:.13 alpha:1];
    UILabel *(^label)(NSString *, CGFloat) = ^UILabel *(NSString *text, CGFloat size) {
        UILabel *l = [UILabel new];
        l.text = text;
        l.font = [UIFont systemFontOfSize:size weight:UIFontWeightSemibold];
        l.textColor = UIColor.whiteColor;
        l.textAlignment = NSTextAlignmentCenter;
        return l;
    };
    utsname u{};
    uname(&u);
    NSString *detail = [NSString stringWithFormat:@"%s   /   iOS %@",u.machine,
                        UIDevice.currentDevice.systemVersion];
    UILabel *device = label(detail, 16);
    device.textColor = [UIColor colorWithWhite:1 alpha:.7];
    self.count = label(@"0", 114);
    self.count.accessibilityIdentifier = @"tap-count";
    UIButtonConfiguration *style = [UIButtonConfiguration filledButtonConfiguration];
    style.title = @"Test touch";
    style.baseBackgroundColor = [UIColor colorWithRed:.31 green:.9 blue:.77 alpha:1];
    style.baseForegroundColor = UIColor.blackColor;
    style.cornerStyle = UIButtonConfigurationCornerStyleCapsule;
    style.buttonSize = UIButtonConfigurationSizeLarge;
    UIButton *button = [UIButton buttonWithConfiguration:style primaryAction:nil];
    [button addTarget:self action:@selector(tap) forControlEvents:UIControlEventTouchUpInside];
    UIStackView *stack = [[UIStackView alloc] initWithArrangedSubviews:
        @[label(@"Virt-IOS", 24), device, self.count, button]];
    stack.axis = UILayoutConstraintAxisVertical;
    stack.spacing = 18;
    stack.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:stack];
    [NSLayoutConstraint activateConstraints:@[
        [stack.centerXAnchor constraintEqualToAnchor:self.view.centerXAnchor],
        [stack.centerYAnchor constraintEqualToAnchor:self.view.centerYAnchor],
        [stack.widthAnchor constraintEqualToConstant:250]
    ]];
}
- (void)tap {
    self.count.text = [NSString stringWithFormat:@"%ld",(long)++self.taps];
}
@end

@interface Scene : UIResponder <UIWindowSceneDelegate>
@property(nonatomic,strong) UIWindow *window;
@end
@implementation Scene
- (void)scene:(UIScene *)scene willConnectToSession:(UISceneSession *)session
      options:(UISceneConnectionOptions *)options {
    self.window = [[UIWindow alloc] initWithWindowScene:(UIWindowScene *)scene];
    self.window.rootViewController = [Counter new];
    [self.window makeKeyAndVisible];
}
@end
@interface App : UIResponder <UIApplicationDelegate>
@end
@implementation App
@end
int main(int argc, char **argv) {
    @autoreleasepool { return UIApplicationMain(argc,argv,nil,NSStringFromClass(App.class)); }
}
