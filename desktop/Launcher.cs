using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Threading.Tasks;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;

[assembly: AssemblyTitle("Live Translator Local")]
[assembly: AssemblyVersion("@VERSION@.0")]

[assembly: AssemblyProduct("Live Translator Local")]
internal static class Launcher {
    const string VersionText = "@VERSION@";
    const string BaseUrl = "https://github.com/sanghun0729/live-translator-local/releases/download/v@VERSION@/";
    const string Filename = "LiveTranslatorLocal.exe";
    static readonly string Pointer = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                                   "LiveTranslatorLocal", "location.txt");
    static string Source { get { return Application.ExecutablePath; } }
    static string Runtime(string home) { return Path.Combine(home, "runtime", "@RUNTIME@".Substring(0,20)); }
    static string AppDir(string home) { return Path.Combine(home, "app", "@APP@".Substring(0,20)); }
    static bool Same(string a, string b) { return String.Equals(Path.GetFullPath(a), Path.GetFullPath(b), StringComparison.OrdinalIgnoreCase); }

    static bool Complete(string target, string hash, string[] required) {
        string marker = Path.Combine(target, ".complete");
        if (!File.Exists(marker) || File.ReadAllText(marker) != hash) return false;
        return HasFiles(target, required);
    }

    static bool HasFiles(string target, string[] required) {
        foreach (var item in required) {
            var fields = item.Split('|');
            var file = new FileInfo(Path.Combine(target, fields[0]));
            if (!file.Exists || file.Length != long.Parse(fields[1])) return false;
        }
        return true;
    }

    static readonly string[] RuntimeFiles = { @RUNTIMEFILES@ };
    static readonly string[] AppFiles = { @APPFILES@ };

    static readonly string PreviousHash = "@PREVIOUS@";
    static readonly string[] Reused = { @REUSED@ };

    static void CopyVerified(string previous, string temp) {
        foreach (string entry in Reused) {
            string[] fields = entry.Split('|');
            string from = Path.Combine(previous, fields[0]);
            string to = Path.Combine(temp, fields[0]);
            Directory.CreateDirectory(Path.GetDirectoryName(to));
            File.Copy(from, to);
            using (var sha = SHA256.Create())
            using (var input = File.OpenRead(to)) {
                string actual = BitConverter.ToString(sha.ComputeHash(input)).Replace("-", "");
                if (!String.Equals(actual, fields[1], StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException("기존 파일 검증 실패");
            }
        }
    }

    static void DownloadApp(string home, Action<string> report) {
        string target = AppDir(home);
        if (Complete(target, "@APP@", AppFiles)) return;
        if (PreviousHash.Length == 64) {
            string previous = Path.Combine(home, "app", PreviousHash.Substring(0,20));
            try {
                string marker = Path.Combine(previous, ".complete");
                if (File.Exists(marker) && File.ReadAllText(marker) == PreviousHash) {
                    report("기존 프로그램 파일 확인 중…");
                    Download("translator-delta.zip", "@DELTA@", @DELTASIZE@L, target, AppFiles, report, previous);
                    return;
                }
            } catch (Exception ex) {
                if (!(ex is IOException || ex is UnauthorizedAccessException ||
                      ex is InvalidDataException || ex is WebException)) throw;
                report("변경분을 적용할 수 없어 전체 앱을 받습니다.");
            }
        }
        Download("translator-app.zip", "@APP@", @APPSIZE@L, target, AppFiles, report);
    }

    static void Download(string name, string hash, long size, string target, string[] required, Action<string> status,
                         string previous = null) {
        string installedHash = previous == null ? hash : "@APP@";
        if (Complete(target, installedHash, required)) return;
        Directory.CreateDirectory(Path.GetDirectoryName(target));
        string temp = target + "." + Guid.NewGuid().ToString("N") + ".tmp";
        string archive = temp + ".zip";
        Directory.CreateDirectory(temp);
        try {
            if (previous != null) CopyVerified(previous, temp);
            string label = previous != null ? "변경분" : name.StartsWith("python") ? "Python" : "번역 프로그램";
            var req = (HttpWebRequest)WebRequest.Create(BaseUrl + name);
            req.UserAgent = "LiveTranslatorLocal/" + VersionText;
            req.Timeout = 30000; req.ReadWriteTimeout = 60000;
            using (var response = req.GetResponse())
            using (var input = response.GetResponseStream())
            using (var output = File.Create(archive)) {
                byte[] buf = new byte[256*1024];
                long total = 0; int count;
                while ((count = input.Read(buf, 0, buf.Length)) > 0) {
                    total += count;
                    if (total > size) throw new InvalidDataException("다운로드 크기 불일치");
                    output.Write(buf, 0, count);
                    status(String.Format("{0} 다운로드   {1:0.0} / {2:0.0} MB", label, total/1e6, size/1e6));
                }
                if (total != size) throw new InvalidDataException("다운로드가 중단되었습니다.");
            }
            using (var sha = SHA256.Create())
            using (var input = File.OpenRead(archive)) {
                if (!String.Equals(BitConverter.ToString(sha.ComputeHash(input)).Replace("-", ""), hash,
                                   StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException("파일 검증 실패: " + name);
            }
            status(label + " 설치 중…");
            using (var stream = File.OpenRead(archive))
            using (var zip = new ZipArchive(stream, ZipArchiveMode.Read)) {
                foreach (var item in zip.Entries) {
                    string path = Path.GetFullPath(Path.Combine(temp, item.FullName));
                    if (!path.StartsWith(temp + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidDataException("잘못된 패키지 경로입니다.");
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    using (var input = item.Open())
                    using (var output = File.Create(path)) input.CopyTo(output);
                }
            }
            if (!HasFiles(temp, required)) throw new InvalidDataException("패키지 구성 확인 실패");
            if (Directory.Exists(target)) {
                // Preserve installed wheels in Lib/site-packages while repairing bundled files.
                foreach (var file in Directory.GetFiles(temp, "*", SearchOption.AllDirectories)) {
                    string dest = Path.Combine(target, file.Substring(temp.Length + 1));
                    Directory.CreateDirectory(Path.GetDirectoryName(dest));
                    if (File.Exists(dest)) {
                        using (var sha = SHA256.Create())
                        using (var old = File.OpenRead(dest))
                        using (var fresh = File.OpenRead(file)) {
                            if (old.Length == fresh.Length && Convert.ToBase64String(sha.ComputeHash(old)) ==
                                Convert.ToBase64String(sha.ComputeHash(fresh))) continue;
                        }
                        File.Replace(file, dest, null);
                    } else File.Move(file, dest);
                }
                AtomicText(Path.Combine(target, ".complete"), installedHash);
            } else {
                File.WriteAllText(Path.Combine(temp, ".complete"), installedHash);
                Directory.Move(temp, target);
            }
        } finally {
            if (File.Exists(archive)) File.Delete(archive);
            if (Directory.Exists(temp)) Directory.Delete(temp, true);
        }
    }

    static void OpenApp(string home, bool setup) {
        var info = new ProcessStartInfo(Path.Combine(Runtime(home), "pythonw.exe"), setup ? "app.py --setup" : "app.py");
        info.UseShellExecute = false; info.WorkingDirectory = AppDir(home);
        info.EnvironmentVariables.Remove("PYTHONPATH");
        info.EnvironmentVariables["PYTHONHOME"] = Runtime(home);
        info.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
        info.EnvironmentVariables["PYTHONUTF8"] = "1";
        info.EnvironmentVariables["LIVE_TRANSLATOR_EXE"] = Path.Combine(home, Filename);
        info.EnvironmentVariables["LIVE_TRANSLATOR_MODELS"] = Path.Combine(home, "models");
        Process.Start(info);
    }

    static void AtomicText(string path, string text) {
        Directory.CreateDirectory(Path.GetDirectoryName(path));
        string tmp = path + Guid.NewGuid().ToString("N") + ".tmp";
        try {
            File.WriteAllText(tmp, text);
            if (File.Exists(path)) File.Replace(tmp, path, null); else File.Move(tmp, path);
        } finally { if (File.Exists(tmp)) File.Delete(tmp); }
    }

    static void Install(string home, Action<string> report) {
        Directory.CreateDirectory(home);
        using (var guard = new FileStream(Path.Combine(home, ".setup.lock"), FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None)) {
            string dest = Path.Combine(home, Filename);
            if (File.Exists(dest) && !Same(Source,dest) && FileVersionInfo.GetVersionInfo(dest).ProductName != "Live Translator Local")
                throw new IOException("같은 이름의 파일이 있습니다. 다른 설치 폴더를 선택하세요.");
            Download("python-win-x64.zip", "@RUNTIME@", @RUNTIMESIZE@L, Runtime(home), RuntimeFiles, report);
            DownloadApp(home, report);
            if (!Same(Source,dest)) {
                string temp = dest + "." + Guid.NewGuid().ToString("N") + ".tmp";
                try {
                    File.Copy(Source,temp);
                    if (File.Exists(dest)) File.Replace(temp,dest,null); else File.Move(temp,dest);
                } finally { if (File.Exists(temp)) File.Delete(temp); }
            }
            AtomicText(Pointer, home);
        }
    }

    static Label Label(string text, int x, int y, int width, int height, float size, Color color, bool bold) {
        return new Label { Text = text, Left = x, Top = y, Width = width, Height = height, ForeColor = color,
            Font = new Font("Malgun Gothic", size, bold ? FontStyle.Bold : FontStyle.Regular) };
    }

    [STAThread]
    static void Main(string[] args) {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
        try {
            string previous = File.Exists(Pointer) ? File.ReadAllText(Pointer).Trim() : "";
            bool known = Path.IsPathRooted(previous) && File.Exists(Path.Combine(previous,Filename));
            bool upgrade = known && args.Length == 2 && args[0] == "--upgrade" && Same(args[1], Path.Combine(previous,Filename));
            if (known && !upgrade) {
                string dest = Path.Combine(previous,Filename);
                if (!Same(Source,dest)) { Process.Start(dest); return; }
                if (Complete(Runtime(previous), "@RUNTIME@", RuntimeFiles) && Complete(AppDir(previous), "@APP@", AppFiles)) {
                    OpenApp(previous,false); return;
                }
            }
            using (var form = new Form()) {
                form.Text = "Live Translator Local";
                form.Icon = Icon.ExtractAssociatedIcon(Source);
                form.AutoScaleMode = AutoScaleMode.Dpi;
                form.StartPosition = FormStartPosition.CenterScreen;
                form.ClientSize = new Size(560, 350);
                form.FormBorderStyle = FormBorderStyle.FixedDialog; form.MaximizeBox = false;
                form.BackColor = Color.FromArgb(20,21,27);
                var accent = Color.FromArgb(169,173,255);
                form.Controls.Add(Label("Live Translator Local   /   v" + VersionText,28,23,480,28,12,accent,true));
                form.Controls.Add(Label(upgrade ? "업데이트 설치" : "번역기를 설치할 위치",26,61,510,52,23,Color.White,true));
                var message = Label("GitHub에서 앱과 Python을, PyPI에서 번역 엔진을 받습니다.\n모델 파일도 선택한 폴더에 저장됩니다.",28,123,505,60,11,Color.Gainsboro,false);
                form.Controls.Add(message);
                var path = new TextBox {Left=28,Top=200,Width=397,Text=known ? previous : Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","Live Translator Local"),
                    BackColor=Color.FromArgb(35,36,45),ForeColor=Color.White,BorderStyle=BorderStyle.FixedSingle,
                    Font=new Font("Segoe UI",11)};
                var browse = new Button {Left=435,Top=198,Width=95,Height=30,Text="폴더 선택",
                    BackColor=Color.FromArgb(35,36,45),ForeColor=Color.White,FlatStyle=FlatStyle.Flat};
                browse.FlatAppearance.BorderColor = Color.FromArgb(74,76,91);
                form.Controls.Add(path); form.Controls.Add(browse);
                browse.Click += (s,e) => { using(var dialog=new FolderBrowserDialog()) {
                    dialog.Description="번역기와 모델을 저장할 폴더"; dialog.SelectedPath=path.Text;
                    if (dialog.ShowDialog(form)==DialogResult.OK) path.Text=dialog.SelectedPath; } };
                var button = new Button { Text = "설치하고 시작", Left = 28, Top = 267, Width = 174, Height = 45,
                    BackColor = Color.FromArgb(89,100,206), ForeColor = Color.White, FlatStyle = FlatStyle.Flat,
                    Font = new Font("Malgun Gothic", 11, FontStyle.Bold) };
                button.FlatAppearance.BorderSize = 0;
                form.Controls.Add(button); form.AcceptButton = button;
                bool busy = false;
                form.FormClosing += (s,e) => { if (busy) e.Cancel = true; };
                button.Click += async (sender, e) => {
                    busy=true; button.Enabled=false; path.Enabled=false; browse.Enabled=false;
                    try {
                        if (!Path.IsPathRooted(path.Text.Trim())) throw new IOException("전체 폴더 경로를 선택하세요.");
                        string home = Path.GetFullPath(path.Text.Trim());
                        var progress = new Progress<string>(v=>message.Text=v);
                        await Task.Run(()=>Install(home, ((IProgress<string>)progress).Report));
                        OpenApp(home,true);
                        busy=false; form.Close();
                    } catch(Exception ex) {
                        busy=false; button.Enabled=true; path.Enabled=!upgrade; browse.Enabled=!upgrade;
                        message.Text="설치 실패 · " + ex.Message; button.Text="다시 시도";
                    }
                };
                if(upgrade) form.Shown += (s,e)=>button.PerformClick();
                Application.Run(form);
            }
        } catch (Exception ex) { MessageBox.Show(ex.Message, "Live Translator Local", MessageBoxButtons.OK, MessageBoxIcon.Error); }
    }
}
