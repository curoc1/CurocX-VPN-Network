using System;
using System.Diagnostics;
using System.IO;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;
using System.Runtime.InteropServices;
[assembly:System.Reflection.AssemblyVersion("1.3.4.0")]
[assembly:System.Reflection.AssemblyProduct("CurocX Network")]

class Desktop : Window {
    [DllImport("dwmapi.dll")]
    static extern int DwmSetWindowAttribute(IntPtr hwnd,int attr,ref int value,int size);
    readonly WebView2 view = new WebView2();
    readonly Process engine = new Process();
    readonly TextBlock status = new TextBlock {Text="CurocX Network açılıyor…",FontSize=21,
        Foreground=Brushes.White,HorizontalAlignment=HorizontalAlignment.Center,
        VerticalAlignment=VerticalAlignment.Center,TextWrapping=TextWrapping.Wrap,Margin=new Thickness(40)};
    bool closing, failed;
    readonly Button retry = new Button { Content="Yeniden dene", Padding=new Thickness(22,10,22,10),
        HorizontalAlignment=HorizontalAlignment.Center, Visibility=Visibility.Collapsed };
    void Problem(string message) {
        if(closing || failed)return;
        failed=true;
        view.Visibility=Visibility.Hidden;
        status.Text=message;
        status.Visibility=retry.Visibility=Visibility.Visible;
    }
    const string Preferences=@"Software\CurocX\Network";
    static bool IsTheme(string name) {
        return Array.IndexOf(new[]{"orbit","iris","lagoon","ember","ice","mono"},name)>=0;
    }
    static string Theme() {
        try {
            using(var key=Microsoft.Win32.Registry.CurrentUser.OpenSubKey(Preferences)) {
                string name=key==null?null:key.GetValue("Theme") as string;
                if(IsTheme(name))return name;
            }
        } catch(UnauthorizedAccessException) {} catch(IOException) {}
        return "orbit";
    }
    static void SaveTheme(string value) {
        if(!IsTheme(value))return;
        try {
            using(var key=Microsoft.Win32.Registry.CurrentUser.CreateSubKey(Preferences))
                key.SetValue("Theme",value);
        } catch(UnauthorizedAccessException) {} catch(IOException) {}
    }
    [STAThread] static int Main() {
        return new Application().Run(new Desktop());
    }
    Desktop() {
        Title="CurocX Network";
        Width=Math.Min(1440,SystemParameters.WorkArea.Width);
        Height=Math.Min(940,SystemParameters.WorkArea.Height);
        MinWidth=720; MinHeight=480;
        WindowStartupLocation=WindowStartupLocation.CenterScreen;
        Background=new SolidColorBrush(Color.FromRgb(8,13,22));
        Content=new Grid { Children={new StackPanel {VerticalAlignment=VerticalAlignment.Center,
            Children={status,retry}}, view} };
        retry.Click+=delegate {
            var next=new Desktop {Width=Width,Height=Height,WindowState=WindowState};
            Application.Current.MainWindow=next;
            next.Show();
            Close();
        };
        view.Visibility=Visibility.Hidden;
        view.DefaultBackgroundColor=System.Drawing.Color.FromArgb(8,13,22);
        SourceInitialized+=delegate {
            int dark=1;
            DwmSetWindowAttribute(new WindowInteropHelper(this).Handle,20,ref dark,4);
        };
        Loaded+=Start;
        Closed+=delegate {
            closing=true;
            view.Dispose();
            try { if(!engine.HasExited) {engine.Kill(); engine.WaitForExit(2000);} }
            catch(InvalidOperationException) {}
            finally {engine.Dispose();}
        };
    }
    async void Start(object sender,RoutedEventArgs e) {
        try {
            string root=AppDomain.CurrentDomain.BaseDirectory;
            var info=new ProcessStartInfo(Path.Combine(root,@"bin\curocx-network.exe"),"serve"){
                UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true,WorkingDirectory=root};
            info.EnvironmentVariables["STUDIO_PORT"]="0";
            engine.StartInfo=info;
            engine.EnableRaisingEvents=true;
            engine.Exited+=delegate {Dispatcher.BeginInvoke(new Action(delegate {
                Problem("Ağ ölçümü durdu. Yeniden denediğinde ölçüm baştan başlayacak.");
            }));};
            engine.Start();
            var first=engine.StandardOutput.ReadLineAsync();
            if(await Task.WhenAny(first,Task.Delay(15000))!=first)throw new TimeoutException();
            Uri home=new Uri(await first);
            if(home.Scheme!="http" || home.Host!="127.0.0.1" || home.Port<1)throw new IOException();
            var env=await CoreWebView2Environment.CreateAsync(null,Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"CurocX Network","View"));
            if(closing)return;
            await view.EnsureCoreWebView2Async(env);
            var core=view.CoreWebView2;
            core.Settings.AreDefaultContextMenusEnabled=false;
            core.Settings.IsStatusBarEnabled=false;
            core.Settings.AreHostObjectsAllowed=false;
            core.NavigationStarting+=(s,a)=> {
                Uri target;
                a.Cancel=!Uri.TryCreate(a.Uri,UriKind.Absolute,out target) ||
                    target.GetLeftPart(UriPartial.Authority)!=home.GetLeftPart(UriPartial.Authority);
            };
            core.NewWindowRequested+=(s,a)=> {
                a.Handled=true;
                Uri u;
                if(Uri.TryCreate(a.Uri,UriKind.Absolute,out u) && a.IsUserInitiated && u.Scheme=="https"
                   && (u.Host=="github.com" || u.Host=="curocx.com" || u.Host=="www.curocx.com"))
                    Process.Start(new ProcessStartInfo(u.AbsoluteUri){UseShellExecute=true});
            };
            core.ProcessFailed+=(s,a)=>{
                if(a.ProcessFailedKind==CoreWebView2ProcessFailedKind.BrowserProcessExited ||
                   a.ProcessFailedKind==CoreWebView2ProcessFailedKind.RenderProcessExited)
                    Problem("Görüntüleme işlemi durdu. Paneli yeniden açabilirsin.");
            };
            core.WebMessageReceived+=(s,a)=>{
                if(a.Source!=home.AbsoluteUri)return;
                try {SaveTheme(a.TryGetWebMessageAsString());} catch(ArgumentException){}
            };
            await core.AddScriptToExecuteOnDocumentCreatedAsync(
                "if(window===top && location.origin==='"+home.GetLeftPart(UriPartial.Authority)+"'){"+
                "localStorage.setItem('studio-theme','"+Theme()+"');"+
                "addEventListener('studio-theme-change',()=>chrome.webview.postMessage(localStorage.getItem('studio-theme')))}");
            core.WindowCloseRequested+=delegate {Close();};
            await core.AddScriptToExecuteOnDocumentCreatedAsync(
                "if(window===top)document.addEventListener('click',e=>{if(e.target.closest('.endStudio')){e.stopImmediatePropagation();window.close()}},true)");
            core.NavigationCompleted+=delegate(object s, CoreWebView2NavigationCompletedEventArgs a){
                if(closing || failed)return;
                if(a.IsSuccess) {status.Visibility=Visibility.Collapsed;view.Visibility=Visibility.Visible;view.Focus();}
                else Problem("Panel açılamadı. Ölçüm hizmetine yeniden bağlanabilirsin.");
            };
            core.Navigate(home.AbsoluteUri);
#if VERIFY
            await Task.Delay(10500);
            File.WriteAllText("result.local.txt",await core.ExecuteScriptAsync("JSON.stringify([document.querySelector('.health')?.innerText,document.querySelectorAll('canvas').length])"));
            using(var output=File.Create("window.local.png"))
                await core.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,output);
            await core.ExecuteScriptAsync("document.querySelector('.endStudio')?.click()");
#endif
        } catch(Exception ex) {
            Problem(ex is WebView2RuntimeNotFoundException ?
                "Microsoft Edge WebView2 Runtime gerekiyor. Windows ayarlarından WebView2’yi onar." :
                "Panel başlatılamadı. CurocX Network kurucusunu yeniden çalıştır.\n"+ex.GetType().Name);
        }
    }
}
