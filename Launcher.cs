using System;
using System.Diagnostics;

class Launcher {
    [STAThread]
    static void Main(string[] args) {
        var psi = new ProcessStartInfo();
        psi.FileName = @"C:\PolyStrata\terminal\.venv\Scripts\pythonw.exe";
        psi.Arguments = "\"C:\\PolyStrata\\desktop_app\\qt_app.py\"";
        psi.WorkingDirectory = @"C:\PolyStrata\desktop_app";
        psi.UseShellExecute = false;
        psi.WindowStyle = ProcessWindowStyle.Normal;
        psi.EnvironmentVariables["PYTHONUTF8"] = "1";
        Process.Start(psi);
    }
}
