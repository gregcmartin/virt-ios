// Local human approval. Only the person at the Mac can accept the modal.
// No review information in command-line arguments, temporary files or stdout.
#import <AppKit/AppKit.h>
int main() {
    @autoreleasepool {
        NSData *data = [NSFileHandle.fileHandleWithStandardInput readDataToEndOfFile];
        NSString *text = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding];
        if (!text.length) return 1;
        NSApplication *app = NSApplication.sharedApplication;
        [app setActivationPolicy:NSApplicationActivationPolicyAccessory];
        NSAlert *alert = [NSAlert new];
        alert.alertStyle = NSAlertStyleWarning;
        alert.messageText = @"Authorize one action on Virt-IOS?";
        alert.informativeText = @"Verify the app, the requested action and the virtual screen.";
        NSScrollView *scroll = [[NSScrollView alloc] initWithFrame:NSMakeRect(0,0,470,350)];
        scroll.hasVerticalScroller = YES;
        NSTextView *view = [[NSTextView alloc] initWithFrame:scroll.contentView.bounds];
        view.string = text;
        view.editable = NO;
        view.font = [NSFont systemFontOfSize:14];
        view.verticallyResizable = YES;
        view.textContainer.widthTracksTextView = YES;
        scroll.documentView = view;
        alert.accessoryView = scroll;
        [alert addButtonWithTitle:@"Cancel"];
        [alert addButtonWithTitle:@"Approve Once"];
        [app activate];
        return [alert runModal] == NSAlertSecondButtonReturn ? 0 : 1;
    }
}
