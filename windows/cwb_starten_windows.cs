using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

internal static class CwbStarten
{
    [STAThread]
    private static void Main()
    {
        string programmordner = AppDomain.CurrentDomain.BaseDirectory;
        var start = new ProcessStartInfo
        {
            FileName = Path.Combine(programmordner, "python", "pythonw.exe"),
            Arguments = "-B -m core.fenster",
            WorkingDirectory = programmordner,
            UseShellExecute = false,
            CreateNoWindow = true
        };
        start.EnvironmentVariables["PYTHONPATH"] = programmordner;

        try
        {
            using (Process.Start(start)) { }
        }
        catch (System.ComponentModel.Win32Exception fehler)
        {
            MessageBox.Show("CWB konnte nicht gestartet werden.\n\n" + fehler.Message,
                            "CWB", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
