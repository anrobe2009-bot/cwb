using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Forms;

internal static class CwbStarten
{
    [STAThread]
    private static int Main(string[] args)
    {
        // Aufrufe aus der MSI (nur bei echter Deinstallation, nie beim Upgrade).
        if (args.Length > 0) { return Deinstallieren.Ausfuehren(args); }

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
            return 1;
        }
        return 0;
    }
}

internal static class Deinstallieren
{
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int MessageBoxW(IntPtr fenster, string text, string titel, uint art);

    private const uint JaNein = 0x4, Frage = 0x20, Hinweis = 0x40;
    private const uint Vorn = 0x10000 | 0x40000;
    private const int Ja = 6;
    private const string Titel = "CWB deinstallieren";

    // Nur diese Eintraege im Datenordner gehoeren CWB. Alles andere bleibt,
    // auch "sicherungen" (ZIP-Sicherungen der Projekte des Benutzers).
    private static readonly Regex Eigene = new Regex(
        @"^(einstellungen\.json|cwb_fehler\.log(\.\d+)?|cwb_absturz\.log|openrouter\.key(\.neu)?" +
        @"|bruecke_zugang\.txt|leitstand_zugang\.txt|leitstand_zustand\.json|kontingent\.json" +
        @"|gemeldet\.json|werkzeugbruecke\.json|status\.(json|tmp)|waechter\.pid|uebernahme\.json" +
        @"|hauptfenster\.sperre|\.toene|\.stimmen|\.ablage|temp|memory_hub|index|wissen" +
        @"|landkarte|eingang|rollen|stammwissen)$",
        RegexOptions.IgnoreCase);

    private static string Merker
    {
        get { return Path.Combine(Path.GetTempPath(), "cwb_daten_loeschen.merker"); }
    }

    public static int Ausfuehren(string[] args)
    {
        bool still = Array.IndexOf(args, "/still") >= 0;
        try
        {
            if (args[0] == "frage" && args.Length > 1) { Fragen(args[1]); }
            else if (args[0] == "stoppen" && args.Length > 1) { Stoppen(args[1]); }
            else if (args[0] == "loeschen") { Loeschen(still); }
            else { return 2; }
            return 0;
        }
        catch (Exception fehler)
        {
            Protokoll("Fehler: " + fehler.Message);
            return 1;
        }
    }

    private static void Fragen(string programmordner)
    {
        if (File.Exists(Merker)) { File.Delete(Merker); }
        int antwort = MessageBoxW(IntPtr.Zero,
            "Auch Einstellungen und Schlüssel löschen?\n\n" +
            "Projektordner und deine eigenen Dateien bleiben immer erhalten.",
            Titel, JaNein | Frage | Vorn);
        if (antwort == Ja) { File.WriteAllText(Merker, "ja"); }
        Stoppen(programmordner);
    }

    // Beendet jeden Prozess, dessen Programmdatei im Programmordner liegt.
    private static void Stoppen(string programmordner)
    {
        string wurzel = Normal(programmordner) + Path.DirectorySeparatorChar;
        int eigener = Process.GetCurrentProcess().Id;
        foreach (Process prozess in Process.GetProcesses())
        {
            try
            {
                if (prozess.Id != eigener && prozess.MainModule.FileName.StartsWith(
                        wurzel, StringComparison.OrdinalIgnoreCase))
                {
                    prozess.Kill();
                    prozess.WaitForExit(5000);
                }
            }
            catch (Exception) { }  // fremde oder schon beendete Prozesse
            finally { prozess.Dispose(); }
        }
    }

    private static void Loeschen(bool still)
    {
        if (!File.Exists(Merker)) { return; }
        File.Delete(Merker);
        var behalten = new List<string>();
        foreach (string variable in new[] { "LOCALAPPDATA", "APPDATA" })
        {
            string basis = Environment.GetEnvironmentVariable(variable);
            if (String.IsNullOrEmpty(basis) || !Path.IsPathRooted(basis)) { continue; }
            DatenordnerLeeren(Normal(Path.Combine(basis, "CWB")), behalten);
        }
        Protokoll("Behalten: " + (behalten.Count == 0 ? "nichts" : String.Join("; ", behalten.ToArray())));
        if (behalten.Count > 0 && !still)
        {
            var text = new StringBuilder("Diese Einträge wurden behalten:\n\n");
            for (int i = 0; i < behalten.Count && i < 15; i++) { text.AppendLine(behalten[i]); }
            if (behalten.Count > 15) { text.AppendLine("und " + (behalten.Count - 15) + " weitere"); }
            MessageBoxW(IntPtr.Zero, text.ToString(), Titel, Hinweis | Vorn);
        }
    }

    private static void DatenordnerLeeren(string ordner, List<string> behalten)
    {
        if (!Directory.Exists(ordner)) { return; }
        if (IstVerweis(ordner)) { behalten.Add(ordner); return; }
        List<string> projekte = Projektpfade(ordner);
        foreach (string eintrag in Directory.GetFileSystemEntries(ordner))
        {
            try
            {
                if (!Eigene.IsMatch(Path.GetFileName(eintrag)) || IstVerweis(eintrag)
                    || EnthaeltProjekt(eintrag, projekte)) { behalten.Add(eintrag); }
                else { Entfernen(eintrag, behalten); }
            }
            catch (Exception fehler)
            {
                behalten.Add(eintrag + " (" + fehler.Message + ")");
            }
        }
        if (Directory.GetFileSystemEntries(ordner).Length == 0) { Directory.Delete(ordner); }
    }

    // In den Einstellungen genannte Ordner, die innerhalb des Datenordners liegen.
    private static List<string> Projektpfade(string ordner)
    {
        var pfade = new List<string>();
        string datei = Path.Combine(ordner, "einstellungen.json");
        if (!File.Exists(datei)) { return pfade; }
        foreach (Match treffer in Regex.Matches(File.ReadAllText(datei), "\"((?:[^\"\\\\]|\\\\.)*)\""))
        {
            string wert = treffer.Groups[1].Value.Replace("\\\\", "\\").Replace("\\/", "/");
            try
            {
                if (wert.Length < 4 || !Path.IsPathRooted(wert)) { continue; }
                string voll = Normal(wert);
                if (voll.StartsWith(ordner + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                {
                    pfade.Add(voll);
                }
            }
            catch (Exception) { }  // kein Pfad
        }
        return pfade;
    }

    private static bool EnthaeltProjekt(string eintrag, List<string> projekte)
    {
        string mit = eintrag + Path.DirectorySeparatorChar;
        foreach (string projekt in projekte)
        {
            if ((projekt + Path.DirectorySeparatorChar).StartsWith(mit, StringComparison.OrdinalIgnoreCase))
            {
                return true;
            }
        }
        return Directory.Exists(eintrag) && HatProjektspur(eintrag);
    }

    private static bool HatProjektspur(string ordner)
    {
        foreach (string unter in Directory.GetDirectories(ordner))
        {
            string name = Path.GetFileName(unter);
            if (name == ".git" || name == ".cwb") { return true; }
            if (!IstVerweis(unter) && HatProjektspur(unter)) { return true; }
        }
        return false;
    }

    // Verweisen (Junction, Symlink) wird nie gefolgt.
    private static void Entfernen(string pfad, List<string> behalten)
    {
        if (IstVerweis(pfad)) { behalten.Add(pfad); return; }
        if (Directory.Exists(pfad))
        {
            foreach (string unter in Directory.GetFileSystemEntries(pfad)) { Entfernen(unter, behalten); }
            if (Directory.GetFileSystemEntries(pfad).Length == 0) { Directory.Delete(pfad); }
        }
        else
        {
            File.SetAttributes(pfad, FileAttributes.Normal);
            File.Delete(pfad);
        }
    }

    private static bool IstVerweis(string pfad)
    {
        return (File.GetAttributes(pfad) & FileAttributes.ReparsePoint) != 0;
    }

    private static string Normal(string pfad)
    {
        return Path.GetFullPath(pfad).TrimEnd('\\', '/');
    }

    private static void Protokoll(string zeile)
    {
        try
        {
            File.AppendAllText(Path.Combine(Path.GetTempPath(), "cwb_deinstallation.txt"),
                               DateTime.Now.ToString("s") + " " + zeile + "\r\n");
        }
        catch (IOException) { }
    }
}
