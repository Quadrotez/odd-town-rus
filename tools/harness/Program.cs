using System.Reflection;
using System.Text;
using System.Text.Json;
using UAssetAPI;
using UAssetAPI.Kismet.Bytecode;
using UAssetAPI.Kismet.Bytecode.Expressions;
using UAssetAPI.UnrealTypes;

static (List<KismetExpression> nodes, List<uint> offs, uint total) CollectNodes(UAsset asset, List<KismetExpression> top)
{
    var nodes = new List<KismetExpression>();
    var offs = new List<uint>();
    uint off = 0;
    foreach (var e in top) e.Visit(asset, ref off, (n, o) => { nodes.Add(n); offs.Add(o); });
    return (nodes, offs, off);
}

static void TransformText(FScriptText ft, Dictionary<string, string> tr, bool convertUnicode)
{
    foreach (var f in typeof(FScriptText).GetFields(BindingFlags.Public | BindingFlags.Instance))
    {
        if (f.FieldType == typeof(KismetExpression))
        {
            var ch = (KismetExpression)f.GetValue(ft);
            if (ch != null) f.SetValue(ft, TransformExpr(ch, tr, convertUnicode));
        }
    }
}

static KismetExpression TransformExpr(KismetExpression e, Dictionary<string, string> tr, bool convertUnicode)
{
    if (e is EX_StringConst s && tr.TryGetValue(s.Value, out var ru) && ru != s.Value)
    {
        if (convertUnicode && ru.Any(c => c > 127)) return new EX_UnicodeStringConst { Value = ru };
        s.Value = ru;
        return s;
    }
    if (e is EX_UnicodeStringConst u && tr.TryGetValue(u.Value, out var ru2) && ru2 != u.Value)
    {
        u.Value = ru2;
        return u;
    }
    var t = e.GetType();
    foreach (var f in t.GetFields(BindingFlags.Public | BindingFlags.Instance))
    {
        var ft = f.FieldType;
        if (ft == typeof(KismetExpression))
        {
            var ch = (KismetExpression)f.GetValue(e);
            if (ch != null) f.SetValue(e, TransformExpr(ch, tr, convertUnicode));
        }
        else if (ft == typeof(KismetExpression[]))
        {
            var arr = (KismetExpression[])f.GetValue(e);
            if (arr != null) for (int i = 0; i < arr.Length; i++) if (arr[i] != null) arr[i] = TransformExpr(arr[i], tr, convertUnicode);
        }
        else if (ft == typeof(FScriptText))
        {
            var v = (FScriptText)f.GetValue(e);
            if (v != null) TransformText(v, tr, convertUnicode);
        }
        else if (ft == typeof(FKismetSwitchCase[]))
        {
            var arr = (FKismetSwitchCase[])f.GetValue(e);
            if (arr != null) for (int i = 0; i < arr.Length; i++)
            {
                var cs = arr[i];
                if (cs.CaseIndexValueTerm != null) cs.CaseIndexValueTerm = TransformExpr(cs.CaseIndexValueTerm, tr, convertUnicode);
                if (cs.CaseTerm != null) cs.CaseTerm = TransformExpr(cs.CaseTerm, tr, convertUnicode);
                arr[i] = cs;
            }
        }
    }
    var vp = t.GetProperty("Value");
    if (vp != null && vp.CanWrite)
    {
        var v = vp.GetValue(e);
        if (v is KismetExpression ch) vp.SetValue(e, TransformExpr(ch, tr, convertUnicode));
        else if (v is KismetExpression[] arr)
        {
            for (int i = 0; i < arr.Length; i++) if (arr[i] != null) arr[i] = TransformExpr(arr[i], tr, convertUnicode);
        }
        else if (v is FScriptText ft) TransformText(ft, tr, convertUnicode);
    }
    return e;
}

if (args[0] == "stubpatch")
{
    // stubpatch <uasset> <uexp> <scriptStart> <storage> <ubergraphExportArrayIdx> <mapJson> <outScriptFile>
    var path = args[1];
    var uexpPath = args[2];
    int scriptStart = int.Parse(args[3]);
    int storage = int.Parse(args[4]);
    int ubergraphIdx = int.Parse(args[5]);
    var map = JsonSerializer.Deserialize<Dictionary<int, int>>(File.ReadAllText(args[6], Encoding.UTF8));
    var outFile = args[7];
    var asset = new UAsset(path, EngineVersion.VER_UE5_5, null, CustomSerializationFlags.SkipLoadingExports);
    byte[] origAll = File.ReadAllBytes(uexpPath);
    var ms0 = new MemoryStream(origAll);
    var reader = new AssetBinaryReader(ms0, true, asset);
    ms0.Seek(scriptStart, SeekOrigin.Begin);
    var top = new List<KismetExpression>();
    while (ms0.Position < scriptStart + storage)
        top.Add(ExpressionSerializer.ReadExpression(reader));
    int remapped = 0;
    foreach (var e in top)
    {
        uint dummy = 0;
        e.Visit(asset, ref dummy, (n, o) =>
        {
            if (n is EX_FinalFunction f && f.StackNode != null && f.StackNode.Index == ubergraphIdx + 1)
            {
                foreach (var p in f.Parameters)
                {
                    if (p is EX_IntConst ic && map.TryGetValue(ic.Value, out var nv)) { ic.Value = nv; remapped++; }
                    if (p is EX_SkipOffsetConst so && map.TryGetValue((int)so.Value, out var nv2)) { so.Value = (uint)nv2; remapped++; }
                }
            }
        });
    }
    var ms = new MemoryStream();
    var writer = new AssetBinaryWriter(ms, asset);
    foreach (var e in top) ExpressionSerializer.WriteExpression(e, writer);
    writer.Flush();
    byte[] newScript = ms.ToArray();
    if (newScript.Length != storage)
    {
        Console.WriteLine(JsonSerializer.Serialize(new { error = $"stub script length changed {newScript.Length} != {storage}" }));
        return;
    }
    File.WriteAllBytes(outFile, newScript);
    Console.WriteLine(JsonSerializer.Serialize(new { remapped }));
    return;
}

if (args[0] == "offsets")
{
    var path = args[1];
    int scriptStart = int.Parse(args[2]);
    int storage = int.Parse(args[3]);
    var asset = new UAsset(path, EngineVersion.VER_UE5_5, null, CustomSerializationFlags.SkipLoadingExports);
    var uexpPath = Path.ChangeExtension(path, ".uexp");
    using var fs = File.OpenRead(uexpPath);
    var reader = new AssetBinaryReader(fs, true, asset);
    fs.Seek(scriptStart, SeekOrigin.Begin);
    var top = new List<KismetExpression>();
    while (fs.Position < scriptStart + storage)
        top.Add(ExpressionSerializer.ReadExpression(reader));
    var (nodes, offs, total) = CollectNodes(asset, top);
    for (int i = 0; i < nodes.Count; i++)
    {
        var n = nodes[i];
        string extra = n switch
        {
            EX_Jump j => $" target={j.CodeOffset}",
            EX_JumpIfNot j => $" target={j.CodeOffset}",
            EX_PushExecutionFlow j => $" target={j.PushingAddress}",
            EX_Skip j => $" target={j.CodeOffset}",
            EX_StringConst s => $" len={s.Value.Length} val={s.Value}",
            EX_UnicodeStringConst s => $" len={s.Value.Length} val={s.Value}",
            EX_Context c => $" off={c.Offset}",
            EX_SkipOffsetConst s => $" val={s.Value}",
            _ => ""
        };
        Console.WriteLine($"NODE {offs[i]} {n.Token}{extra}");
    }
    Console.WriteLine($"TOTAL {total}");
    return;
}

if (args[0] == "roundtrip")
{
    var path = args[1];
    int scriptStart = int.Parse(args[2]);
    int storage = int.Parse(args[3]);
    var asset = new UAsset(path, EngineVersion.VER_UE5_5, null, CustomSerializationFlags.SkipLoadingExports);
    var uexpPath = Path.ChangeExtension(path, ".uexp");
    byte[] origAll = File.ReadAllBytes(uexpPath);
    byte[] origScript = origAll.AsSpan(scriptStart, storage).ToArray();
    var ms0 = new MemoryStream(origAll);
    var reader = new AssetBinaryReader(ms0, true, asset);
    ms0.Seek(scriptStart, SeekOrigin.Begin);
    var top = new List<KismetExpression>();
    while (ms0.Position < scriptStart + storage)
        top.Add(ExpressionSerializer.ReadExpression(reader));
    var ms = new MemoryStream();
    var writer = new AssetBinaryWriter(ms, asset);
    foreach (var e in top) ExpressionSerializer.WriteExpression(e, writer);
    writer.Flush();
    byte[] newScript = ms.ToArray();
    int diffs = 0; int firstDiff = -1;
    for (int i = 0; i < Math.Min(origScript.Length, newScript.Length); i++)
        if (origScript[i] != newScript[i]) { diffs++; if (firstDiff < 0) firstDiff = i; }
    Console.WriteLine($"roundtrip expressions={top.Count} origLen={origScript.Length} newLen={newScript.Length} byteDiffs={diffs} firstDiffAt={firstDiff}");
    return;
}

if (args[0] == "parse")
{
    var path = args[1];
    int scriptStart = int.Parse(args[2]);
    int storage = int.Parse(args[3]);
    var asset = new UAsset(path, EngineVersion.VER_UE5_5, null, CustomSerializationFlags.SkipLoadingExports);
    var uexpPath = Path.ChangeExtension(path, ".uexp");
    using var fs = File.OpenRead(uexpPath);
    var reader = new AssetBinaryReader(fs, true, asset);
    fs.Seek(scriptStart, SeekOrigin.Begin);
    long end = scriptStart + storage;
    int idx = 0;
    uint totalIcode = 0;
    while (fs.Position < end)
    {
        long diskPos = fs.Position;
        KismetExpression expr;
        try { expr = ExpressionSerializer.ReadExpression(reader); }
        catch (Exception ex) { Console.WriteLine($"PARSE FAIL at idx={idx} disk={diskPos - scriptStart}: {ex.Message}"); break; }
        uint icodeStart = totalIcode;
        uint icode = totalIcode;
        var extras = new List<string>();
        expr.Visit(asset, ref icode, (e, o) =>
        {
            switch (e)
            {
                case EX_Jump j: extras.Add($"JUMP@{o}-> {j.CodeOffset}"); break;
                case EX_JumpIfNot j: extras.Add($"JUMPIFNOT@{o}-> {j.CodeOffset}"); break;
                case EX_PushExecutionFlow j: extras.Add($"PUSHFLOW@{o}-> {j.PushingAddress}"); break;
                case EX_Skip j: extras.Add($"SKIP@{o}-> {j.CodeOffset}"); break;
                case EX_Context j: extras.Add($"CTX@{o} off={j.Offset} objSz={j.ObjectExpression.GetSize(asset)} ctxSz={j.ContextExpression.GetSize(asset)} totSz={j.GetSize(asset)}"); break;
                case EX_SwitchValue j: extras.Add($"SWITCH@{o} end->{j.EndGotoOffset} cases={j.Cases.Length}"); break;
                case EX_SkipOffsetConst j: extras.Add($"SKIPCONST@{o}={j.Value}"); break;
                case EX_StringConst s: extras.Add($"STR@{o}={s.Value}"); break;
                case EX_UnicodeStringConst s: extras.Add($"USTR@{o}={s.Value}"); break;
                case EX_TextConst t: extras.Add($"TEXT@{o} type={t.Value?.TextLiteralType}"); break;
                case EX_ComputedJump j:
                    {
                        var sub = new List<string>();
                        uint oo = 0;
                        j.CodeOffsetExpression.Visit(asset, ref oo, (n, no) =>
                        {
                            if (n is EX_IntConst ic) sub.Add($"IntConst@{no}={ic.Value}");
                            if (n is EX_SkipOffsetConst sc) sub.Add($"SkipOffsetConst@{no}={sc.Value}");
                        });
                        extras.Add($"COMPJUMP@{o} operand={j.CodeOffsetExpression.Token} [{string.Join(",", sub)}]");
                        break;
                    }
            }
        });
        Console.WriteLine($"{idx} disk={diskPos - scriptStart} token={expr.Token} diskSize={fs.Position - diskPos} icodeStart={icodeStart} icodeSize={icode - icodeStart} [{string.Join("; ", extras)}]");
        totalIcode = icode;
        idx++;
    }
    Console.WriteLine($"done idx={idx} consumedDisk={fs.Position - scriptStart} totalIcode={totalIcode} storage={storage}");
    return;
}

// patch <uasset> <uexp> <scriptStart> <storage> <translations.json> <outUexp>
{
    var path = args[1];
    var uexpPath = args[2];
    int scriptStart = int.Parse(args[3]);
    int storage = int.Parse(args[4]);
    var trPath = args[5];
    var outUexp = args[6];
    string mode = args.Length > 7 ? args[7] : "unicodewide";
    bool convertUnicode = mode.StartsWith("unicode");
    bool jumpChars = mode.Contains("char");
    var tr = JsonSerializer.Deserialize<Dictionary<string, string>>(File.ReadAllText(trPath, Encoding.UTF8));
    var asset = new UAsset(path, EngineVersion.VER_UE5_5, null, CustomSerializationFlags.SkipLoadingExports);
    byte[] origUexp = File.ReadAllBytes(uexpPath);
    var ms0 = new MemoryStream(origUexp);
    var reader = new AssetBinaryReader(ms0, true, asset);
    ms0.Seek(scriptStart, SeekOrigin.Begin);
    var top = new List<KismetExpression>();
    while (ms0.Position < scriptStart + storage)
        top.Add(ExpressionSerializer.ReadExpression(reader));
    if (ms0.Position != scriptStart + storage)
    {
        Console.WriteLine(JsonSerializer.Serialize(new { error = $"consumed {ms0.Position - scriptStart} != storage {storage}" }));
        return;
    }

    var (nodes, offsOld, totalOld) = CollectNodes(asset, top);
    var nodeIndex = new Dictionary<KismetExpression, int>();
    for (int i = 0; i < nodes.Count; i++) nodeIndex[nodes[i]] = i;
    var oldOffSet = new HashSet<uint>(offsOld) { totalOld };

    // record replacements with jump/header deltas (computed on the original tree)
    var replaced = new List<string>();
    var corrections = new List<(uint oldOff, int jumpDelta, int headerDelta)>();
    foreach (var n in nodes)
    {
        if (n is EX_StringConst s && tr.TryGetValue(s.Value, out var ru) && ru != s.Value)
        {
            bool convert = convertUnicode && ru.Any(c => c > 127);
            int jumpDelta = convert
                ? (jumpChars ? ru.Length - s.Value.Length : 2 * (ru.Length + 1) - (s.Value.Length + 1))
                : (jumpChars ? ru.Length - s.Value.Length : Encoding.UTF8.GetByteCount(ru) - Encoding.UTF8.GetByteCount(s.Value));
            int headerDelta = convert
                ? 2 * (ru.Length + 1) - (s.Value.Length + 1)
                : Encoding.UTF8.GetByteCount(ru) - Encoding.UTF8.GetByteCount(s.Value);
            corrections.Add((offsOld[nodeIndex[n]], jumpDelta, headerDelta));
            replaced.Add(s.Value);
        }
        else if (n is EX_UnicodeStringConst u && tr.TryGetValue(u.Value, out var ru2) && ru2 != u.Value)
        {
            int jumpDelta = jumpChars ? ru2.Length - u.Value.Length : 2 * (ru2.Length - u.Value.Length);
            corrections.Add((offsOld[nodeIndex[n]], jumpDelta, 2 * (ru2.Length - u.Value.Length)));
            replaced.Add(u.Value);
        }
    }
    if (replaced.Count == 0)
    {
        Console.WriteLine(JsonSerializer.Serialize(new { error = "no replacements" }));
        return;
    }

    // transform tree: non-ASCII replacements become EX_UnicodeStringConst
    for (int i = 0; i < top.Count; i++) top[i] = TransformExpr(top[i], tr, convertUnicode);

    corrections.Sort((a, b) => a.oldOff.CompareTo(b.oldOff));
    long NewOff(long oldOff)
    {
        long d = 0;
        foreach (var c in corrections) if (c.oldOff < oldOff) d += c.jumpDelta;
        return oldOff + d;
    }
    uint Map(uint target, string what)
    {
        if (!oldOffSet.Contains(target)) throw new Exception($"unmapped jump target {target} ({what})");
        return (uint)NewOff(target);
    }
    long totalDelta = corrections.Sum(c => (long)c.headerDelta);
    uint totalNewEngine = (uint)(totalOld + totalDelta);

    int unmappedComputed = 0;
    foreach (var n in nodes)
    {
        switch (n)
        {
            case EX_Jump j: j.CodeOffset = Map(j.CodeOffset, "EX_Jump"); break;
            case EX_JumpIfNot j: j.CodeOffset = Map(j.CodeOffset, "EX_JumpIfNot"); break;
            case EX_PushExecutionFlow j: j.PushingAddress = Map(j.PushingAddress, "EX_PushExecutionFlow"); break;
            case EX_Skip j:
                {
                    int i = nodeIndex[n];
                    uint targetOld = offsOld[i] + 5 + j.CodeOffset;
                    uint targetNew = Map(targetOld, "EX_Skip");
                    j.CodeOffset = targetNew - (uint)NewOff(offsOld[i]) - 5;
                    break;
                }
            case EX_Context c:
                {
                    long sz = c.ContextExpression.GetSize(asset);
                    uint dummy = 0;
                    c.ContextExpression.Visit(asset, ref dummy, (n, o) =>
                    {
                        if (n is EX_UnicodeStringConst u && jumpChars) sz -= (u.Value.Length + 1);
                        if (n is EX_StringConst s2 && !jumpChars) sz += Encoding.UTF8.GetByteCount(s2.Value) - s2.Value.Length;
                    });
                    c.Offset = (uint)sz;
                    break;
                }
            case EX_SwitchValue sw:
                sw.EndGotoOffset = Map(sw.EndGotoOffset, "EX_SwitchValue.EndGotoOffset");
                for (int i = 0; i < sw.Cases.Length; i++)
                {
                    var cs = sw.Cases[i];
                    cs.NextOffset = Map(cs.NextOffset, "EX_SwitchValue.NextOffset");
                    sw.Cases[i] = cs;
                }
                break;
            case EX_SkipOffsetConst so:
                if (oldOffSet.Contains(so.Value)) so.Value = Map(so.Value, "EX_SkipOffsetConst");
                break;
            case EX_ComputedJump cj:
                if (cj.CodeOffsetExpression is EX_IntConst ic && ic.Value >= 0 && oldOffSet.Contains((uint)ic.Value))
                    ic.Value = (int)Map((uint)ic.Value, "EX_ComputedJump");
                else if (cj.CodeOffsetExpression is EX_IntConst)
                    unmappedComputed++;
                break;
        }
    }

    // serialize
    var ms = new MemoryStream();
    var writer = new AssetBinaryWriter(ms, asset);
    foreach (var e in top) ExpressionSerializer.WriteExpression(e, writer);
    writer.Flush();
    byte[] newScript = ms.ToArray();

    // verify reparse: structure, strings, jumps land on Visit offsets, total matches
    var ms2 = new MemoryStream(newScript);
    var reader2 = new AssetBinaryReader(ms2, true, asset);
    var top2 = new List<KismetExpression>();
    while (ms2.Position < newScript.Length)
        top2.Add(ExpressionSerializer.ReadExpression(reader2));
    if (top2.Count != top.Count) { Console.WriteLine(JsonSerializer.Serialize(new { error = $"reparse count {top2.Count} != {top.Count}" })); return; }
    var (nodes2, offs2, total2) = CollectNodes(asset, top2);
    var offSet2 = new HashSet<uint>(offs2) { total2 };
    var badJumps = new List<string>();
    foreach (var n in nodes2)
    {
        void Check(uint target, string what) { if (!offSet2.Contains(target)) badJumps.Add($"{what}={target}"); }
        switch (n)
        {
            case EX_Jump j: Check(j.CodeOffset, "Jump"); break;
            case EX_JumpIfNot j: Check(j.CodeOffset, "JumpIfNot"); break;
            case EX_PushExecutionFlow j: Check(j.PushingAddress, "PushFlow"); break;
            case EX_SwitchValue sw:
                Check(sw.EndGotoOffset, "SwitchEnd");
                foreach (var cs in sw.Cases) Check(cs.NextOffset, "SwitchNext");
                break;
        }
    }
    if (mode != "unicodewide")
    {
        Console.Error.WriteLine($"skip verify (mode={mode}) badJumps={badJumps.Count} total2={total2} totalNewEngine={totalNewEngine}");
    }
    else
    {
        if (badJumps.Count > 0) { Console.WriteLine(JsonSerializer.Serialize(new { error = "bad jumps after reparse: " + string.Join(";", badJumps) })); return; }
        if (total2 != totalNewEngine) { Console.WriteLine(JsonSerializer.Serialize(new { error = $"engine total mismatch reparse={total2} computed={totalNewEngine}" })); return; }
    }

    var strs = new List<string>();
    foreach (var n in nodes2)
    {
        if (n is EX_StringConst s) strs.Add(s.Value);
        if (n is EX_UnicodeStringConst s2) strs.Add(s2.Value);
    }

    // splice into uexp copy, update header int32s at scriptStart-8
    var outBytes = new List<byte>();
    outBytes.AddRange(origUexp.AsSpan(0, scriptStart - 8));
    outBytes.AddRange(BitConverter.GetBytes((int)totalNewEngine));
    outBytes.AddRange(BitConverter.GetBytes(newScript.Length));
    outBytes.AddRange(newScript);
    outBytes.AddRange(origUexp.AsSpan(scriptStart + storage));
    File.WriteAllBytes(outUexp, outBytes.ToArray());
    Console.WriteLine(JsonSerializer.Serialize(new
    {
        replaced,
        diskDelta = newScript.Length - storage,
        newTotalIcode = (int)totalNewEngine,
        newStorage = newScript.Length,
        unmappedComputed,
        strings = strs
    }));
}
