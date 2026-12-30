using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
[assembly: AssemblyTitle("LBR DJ Library Manager 3.1 FINAL (locale)")]
[assembly: AssemblyCompany("LBR Software")]
[assembly: AssemblyProduct("LBR DJ Library Manager")]
[assembly: AssemblyDescription("PERFORMANCE 3.1 FINAL locale, non publiée")]
[assembly: AssemblyVersion("3.1.0.5")]
[assembly: AssemblyFileVersion("3.1.0.5")]
[assembly: AssemblyInformationalVersion("3.1 FINAL LOCAL 4")]
// Même principe que le lanceur de la 3.0.1. Verrou et profil différents : les deux versions ne partagent rien.
internal static class Lanceur {
    const string Titre = "LBR DJ Library Manager 3.1";
    [MTAThread]        // en STA, .NET attend la fin du programme à travers COM, qui peut ne jamais répondre
    static int Main(string[] arguments) {
        bool essai = arguments.Length == 1 && arguments[0] == "--auto-test";
        bool premier;
        using (Mutex verrou = new Mutex(true, @"Local\LBRSoftware.DJLibraryManager.3.1", out premier)) {
            if (!premier) {
                if (!essai) MessageBox.Show("LBR DJ Library Manager 3.1 est déjà ouvert.", Titre, MessageBoxButtons.OK, MessageBoxIcon.Information);
                return 2;
            }
            try {
                string racine = AppDomain.CurrentDomain.BaseDirectory;
                string python = Path.Combine(racine, @"_internal\python\pythonw.exe");
                string programme = Path.Combine(racine, @"_internal\app\Application_Qt\demarrer.pyw");
                if (!File.Exists(python) || !File.Exists(programme))
                    throw new FileNotFoundException("Dossier incomplet. Extrais de nouveau tout le contenu du fichier ZIP, puis relance le logiciel.");
                ProcessStartInfo info = new ProcessStartInfo(python, "-I -B -X utf8 \"" + programme + "\"" + (essai ? " --auto-test" : ""));
                info.WorkingDirectory = Path.GetDirectoryName(programme);
                info.UseShellExecute = false;
                info.CreateNoWindow = true;
                using (Process processus = Process.Start(info)) {
                    processus.WaitForExit();
                    return processus.ExitCode;
                }
            } catch (Exception erreur) {
                if (!essai) MessageBox.Show(erreur.Message, Titre, MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 10;
            } finally { verrou.ReleaseMutex(); }
        }
    }
}
