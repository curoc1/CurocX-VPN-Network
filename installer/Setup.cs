using System;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Windows.Media.Imaging;
using System.Diagnostics;
using System.Reflection;
using System.Threading.Tasks;
[assembly:AssemblyVersion("1.3.4.0")]
[assembly:AssemblyProduct("CurocX Network")]
[assembly:AssemblyTitle("CurocX Network Kurulumu")]

class Setup {
    static Stream Asset(string name) {return Assembly.GetExecutingAssembly().GetManifestResourceStream(name);}
    static readonly string Root=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),@"Programs\CurocX Network");
    static readonly string AppPath=Path.Combine(Root,"CurocX Network.exe");
    static bool Busy() {
        foreach(var p in Process.GetProcessesByName("CurocX Network")) {
            using(p) {try {if(String.Equals(p.MainModule.FileName,AppPath,StringComparison.OrdinalIgnoreCase))return true;}
                catch(System.ComponentModel.Win32Exception){} catch(InvalidOperationException){}}
        }
        return false;
    }
    static bool SameEngine() {
        string engine=Path.Combine(Root,@"bin\curocx-network.exe");
        if(!File.Exists(engine))return false;
        using(var sha=System.Security.Cryptography.SHA256.Create())
        using(var file=File.OpenRead(engine))
            return BitConverter.ToString(sha.ComputeHash(file)).Replace("-","")==
                "BB8BE2C5629CBC24D01321D58254F9209659C0AC5A68A074D25E3C6E51406A00";
    }
    static void Verify(string root) {
        using(var reader=new StreamReader(Asset("Checksums")))
        using(var sha=System.Security.Cryptography.SHA256.Create()) {
            string entry;
            while((entry=reader.ReadLine())!=null) {
                using(var file=File.OpenRead(Path.Combine(root,entry.Substring(65)))) {
                    var hash=BitConverter.ToString(sha.ComputeHash(file)).Replace("-","");
                    if(!String.Equals(hash,entry.Substring(0,64),StringComparison.OrdinalIgnoreCase))
                        throw new InvalidDataException();
                }
            }
        }
    }
    static void Extract(string args) {
        string file=Path.Combine(Path.GetTempPath(),Guid.NewGuid().ToString("N")+".exe");
        try {
            using(var src=Asset("Package"))
            using(var dst=new FileStream(file,FileMode.CreateNew,FileAccess.Write,FileShare.None))src.CopyTo(dst);
            using(var child=Process.Start(new ProcessStartInfo(file,"/S "+args){UseShellExecute=false})) {
                child.WaitForExit();
                if(child.ExitCode!=0)throw new IOException();
            }
        } finally {File.Delete(file);}
    }
    [STAThread] static int Main(string[] args) {
        if(args.Length>0) {
            if(args.Length!=2 || args[0]!="--extract" || Directory.Exists(args[1]) || File.Exists(args[1]))return 2;
            Extract("/ExtractOnly /D="+Path.GetFullPath(args[1]));
            Verify(args[1]);
            return 0;
        }
        using(var mutex=new System.Threading.Mutex(false,@"Local\CurocXNetworkSetup134")) {
            try {if(!mutex.WaitOne(0))return 1;} catch(System.Threading.AbandonedMutexException) {}
            var app=new Application();
            var win=(Window)XamlReader.Load(Asset("View"));
            var img=new BitmapImage();
            img.BeginInit();img.StreamSource=Asset("Earth");img.EndInit();
            ((Image)win.FindName("Earth")).Source=img;
            var action=(Button)win.FindName("Install");
            var close=(Button)win.FindName("Dismiss");
            var shortcut=(CheckBox)win.FindName("Shortcut");
            var progress=(ProgressBar)win.FindName("Progress");
            var info=(TextBlock)win.FindName("Info");
            if(File.Exists(Path.Combine(Root,@"bin\curocx-network.exe")))action.Content="Güncelle ve aç";
            win.MouseLeftButtonDown+=(s,e)=>{if(e.ButtonState==System.Windows.Input.MouseButtonState.Pressed)win.DragMove();};
            win.Closing+=(s,e)=>e.Cancel=!action.IsEnabled;
            close.Click+=delegate {win.Close();};
            action.Click+=async delegate {
                if(Busy()){info.Text="Önce açık CurocX Network penceresini kapat.";return;}
                string option=shortcut.IsChecked==true?"":"/NoDesktop";
                action.IsEnabled=close.IsEnabled=shortcut.IsEnabled=false;
                action.Content="Kuruluyor…";
                progress.Visibility=Visibility.Visible;
                info.Text="Uygulama ve harita dosyaları hazırlanıyor…";
                try {
                    await Task.Run(()=>Extract(option+(SameEngine()?" /KeepEngine":"")));
                    info.Text="Dosyalar doğrulanıyor…";
                    await Task.Run(()=>Verify(Root));
                    Process.Start(new ProcessStartInfo(AppPath){WorkingDirectory=Root,UseShellExecute=false});
                    action.IsEnabled=true;
                    win.Close();
                } catch(InvalidDataException) {
                    info.Text="Dosya doğrulaması başarısız. Kurucuyu yeniden indir.";
                    progress.Visibility=Visibility.Collapsed;
                    action.IsEnabled=close.IsEnabled=shortcut.IsEnabled=true;
                    action.Content="Tekrar dene";
                } catch(Exception) {
                    info.Text="Kurulum tamamlanamadı. Disk alanını kontrol et ve açık CurocX uygulamalarını kapat.";
                    progress.Visibility=Visibility.Collapsed;
                    action.IsEnabled=close.IsEnabled=shortcut.IsEnabled=true;
                    action.Content="Tekrar dene";
                }
            };
            return app.Run(win);
        }
    }
}
