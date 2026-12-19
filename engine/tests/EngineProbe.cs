// Standalone process for the native ABI checks. No client, plugin or network.
// EngineBinding is compiled in TAVERN_QA mode with this role's verified digest.
internal static class EngineProbe {
    const int Limit = 16 * 1024 * 1024;

    // Keep complete responses inside this process. Only the status, digest
    // and a small ASCII subset of the diagnostic fields cross the pipe.
    static string Digest(IntPtr buffer, int size) {
        if (size > Limit || size < -2) throw new InvalidDataException();
        byte[] data = new byte[Math.Max(size, 0)];
        if (size > 0) Marshal.Copy(buffer, data, 0, size);
        using (var hash = System.Security.Cryptography.SHA256.Create()) {
            return size.ToString() + ":" + BitConverter.ToString(hash.ComputeHash(data)).Replace("-", "");
        }
    }

    static string Side(EngineBinding.Record read, IntPtr buffer) {
        int n = read(buffer, (UIntPtr)Limit);
        if (n < 0) throw new InvalidDataException();
        return Digest(buffer, n);
    }

    static string Step(ulong seed, int action, IntPtr buffer) {
        // Match the capacity used by the existing C# adapter.
        int n = EngineBinding.Api.lobby_step(seed, action, buffer, (UIntPtr)65536);
        if (n > 65536) throw new InvalidDataException();
        string signature = Digest(buffer, n);
        var summary = new System.Text.StringBuilder();
        if (n > 0) {
            byte[] data = new byte[n];
            Marshal.Copy(buffer, data, 0, n);
            foreach (string line in System.Text.Encoding.UTF8.GetString(data).Split('\n')) {
                if (!line.StartsWith("M|", StringComparison.Ordinal) &&
                    !line.StartsWith("A|", StringComparison.Ordinal)) continue;
                string[] fields = line.Split('|');
                if (fields[0] == "M") {
                    // turn, gold, tier, health, armor, place, done
                    foreach (int i in new int[] {1,2,3,4,5,9,11})
                        summary.Append(" ").Append(int.Parse(fields[i]));
                } else {
                    if (!System.Text.RegularExpressions.Regex.IsMatch(fields[2], @"^[a-z_0-9-]{1,32}$"))
                        throw new InvalidDataException();
                    summary.Append(" ").Append(int.Parse(fields[1])).Append("/").Append(fields[2])
                           .Append("/").Append(int.Parse(fields[3])).Append("/").Append(int.Parse(fields[4]));
                }
            }
        }
        return signature + " " + Side(EngineBinding.Api.lobby_history, buffer)
            + " " + Side(EngineBinding.Api.lobby_end_steps, buffer)
            + " " + Side(EngineBinding.Api.lobby_replay, buffer) + summary.ToString();
    }

    static int Main(string[] args) {
        System.Threading.Thread.CurrentThread.CurrentCulture = System.Globalization.CultureInfo.InvariantCulture;
        EngineBinding.LibraryPath = args[0];
        IntPtr buffer = Marshal.AllocHGlobal(Limit);
        try {
            // Force the real static constructor and all delegate bindings before readiness.
            if (EngineBinding.Api.lobby_time_ns(7) != 0) return 2;
            Console.WriteLine("READY");
            string line;
            while ((line = Console.ReadLine()) != null) {
                string[] request = line.Split(' ');
                Console.WriteLine(Step(ulong.Parse(request[0]), int.Parse(request[1]), buffer));
            }
            return 0;
        } catch (Exception error) {
            Console.WriteLine("ERROR " + error.GetBaseException().GetType().Name);
            return 1;
        } finally {
            Marshal.FreeHGlobal(buffer);
        }
    }
}
