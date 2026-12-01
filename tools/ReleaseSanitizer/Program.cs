using System.Buffers.Binary;
using System.IO.Compression;
using System.Reflection.Metadata;
using System.Reflection.Metadata.Ecma335;
using System.Reflection.PortableExecutable;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

if (args.Length != 3)
{
    Console.Error.WriteLine("Usage: ReleaseSanitizer <input.zip> <output.zip> <repository-url>");
    return 2;
}

string? stagedPath = null;
try
{
    var inputPath = Path.GetFullPath(args[0]);
    var outputPath = Path.GetFullPath(args[1]);
    var repositoryUrl = args[2].TrimEnd('/');
    var forbiddenTerms = (Environment.GetEnvironmentVariable("SANITIZER_FORBIDDEN_TERMS") ?? string.Empty)
        .Split([',', ';', '\r', '\n'], StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
    if (forbiddenTerms.Length == 0)
        throw new PrivacyException("The identifier policy is required.");

    if (string.Equals(inputPath, outputPath, StringComparison.OrdinalIgnoreCase))
        throw new PrivacyException("Input and output paths must differ.");

    if (File.Exists(outputPath))
        throw new PrivacyException("The output must not already exist.");

    ArtifactPackage.Audit(inputPath, repositoryUrl, forbiddenTerms, false);
    Directory.CreateDirectory(Path.GetDirectoryName(outputPath)!);
    stagedPath = Path.Combine(Path.GetDirectoryName(outputPath)!, $".audit-{Guid.NewGuid():N}.tmp");
    ArtifactPackage.Repack(inputPath, stagedPath);
    ArtifactPackage.Audit(stagedPath, repositoryUrl, forbiddenTerms, true);

    var hash = Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(stagedPath)));
    File.Move(stagedPath, outputPath);
    stagedPath = null;
    Console.WriteLine("Package privacy checks passed.");
    Console.WriteLine($"SHA256: {hash}");
    return 0;
}
catch (PrivacyException exception)
{
    Console.Error.WriteLine($"Release rejected: {exception.Message}");
    return 1;
}
catch (Exception)
{
    // Exception messages, paths and stack traces may contain private source data.
    Console.Error.WriteLine("Release rejected: invalid package or file operation failed.");
    return 1;
}
finally
{
    if (stagedPath is not null)
    {
        try { File.Delete(stagedPath); }
        catch { /* No partially audited file is exposed at the output path. */ }
    }
}

internal sealed class PrivacyException(string message) : Exception(message);

internal static partial class ArtifactPackage
{
    private static readonly DateTimeOffset FixedTimestamp =
        new(1980, 1, 1, 0, 0, 0, TimeSpan.Zero);

    public static void Audit(
        string archivePath,
        string repositoryUrl,
        IReadOnlyList<string> forbiddenTerms,
        bool requireNormalizedArchive)
    {
        using var archive = ZipFile.OpenRead(archivePath);
        if (archive.Entries.Count == 0)
            throw new PrivacyException("The package is empty.");

        if (archive.Entries.Count > 16 || archive.Entries.Sum(entry => entry.Length) > 64 * 1024 * 1024)
            throw new PrivacyException("Package size limit exceeded.");

        var manifests = new List<JsonDocument>();
        var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var entry in archive.Entries)
        {
            ScanText("Package filename", entry.FullName, forbiddenTerms);
            if (!Regex.IsMatch(entry.FullName, @"\A[A-Za-z][A-Za-z0-9_.-]*\.(?:dll|json)\z") ||
                !names.Add(entry.FullName) || entry.Length > 32 * 1024 * 1024)
                throw new PrivacyException("Invalid or duplicate package filename, or oversized entry.");
            if (entry.FullName != entry.Name || entry.Name.Length == 0)
                throw new PrivacyException("Nested or directory entries are not allowed.");

            var extension = Path.GetExtension(entry.Name);
            if (!extension.Equals(".dll", StringComparison.OrdinalIgnoreCase) &&
                !extension.Equals(".json", StringComparison.OrdinalIgnoreCase))
            {
                throw new PrivacyException("Unexpected package file.");
            }

            using var stream = entry.Open();
            using var buffer = new MemoryStream();
            stream.CopyTo(buffer);
            var bytes = buffer.ToArray();

            ScanStrings(entry.Name, bytes, forbiddenTerms,
                wholeIdentifiers: extension.Equals(".dll", StringComparison.OrdinalIgnoreCase));

            if (extension.Equals(".dll", StringComparison.OrdinalIgnoreCase))
                AuditAssembly(entry.Name, bytes, forbiddenTerms);

            if (extension.Equals(".json", StringComparison.OrdinalIgnoreCase) &&
                !entry.Name.EndsWith(".deps.json", StringComparison.OrdinalIgnoreCase))
            {
                manifests.Add(JsonDocument.Parse(bytes));
            }
            if (extension.Equals(".json", StringComparison.OrdinalIgnoreCase))
            {
                using var document = JsonDocument.Parse(bytes);
                ScanJson(document.RootElement, forbiddenTerms);
            }

            // ZIP DOS timestamps are wall-clock values without a timezone.
            if (requireNormalizedArchive && entry.LastWriteTime.DateTime != FixedTimestamp.DateTime)
                throw new PrivacyException("Package timestamps are not normalized.");
        }

        if (manifests.Count != 1)
            throw new PrivacyException("The package must contain exactly one plugin manifest.");

        using var manifest = manifests[0];
        var root = manifest.RootElement;
        var internalName = RequireString(root, "InternalName");
        RequireString(root, "AssemblyVersion");
        if (RequireString(root, "Author") != "renasagi")
            throw new PrivacyException("Unexpected manifest author.");
        if (!names.SetEquals([internalName + ".dll", internalName + ".json", internalName + ".deps.json"]))
            throw new PrivacyException("Only the plugin DLL, manifest and dependency JSON are allowed.");
        foreach (var key in new[] { "WorkingPluginId", "InstalledFromUrl", "LocalPath", "ScheduledForDeletion" })
            if (root.TryGetProperty(key, out _))
                throw new PrivacyException("Installation metadata is not allowed.");
        var manifestRepo = RequireString(root, "RepoUrl").TrimEnd('/');
        if (!string.Equals(manifestRepo, repositoryUrl, StringComparison.Ordinal))
            throw new PrivacyException("The manifest repository URL does not match the public feed.");

        if (requireNormalizedArchive)
            AuditZipHeaders(archivePath);
    }

    public static void Repack(string inputPath, string outputPath)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(outputPath)!);

        using (var input = ZipFile.OpenRead(inputPath))
        using (var outputStream = new FileStream(outputPath, FileMode.Create, FileAccess.ReadWrite, FileShare.None))
        using (var output = new ZipArchive(outputStream, ZipArchiveMode.Create))
        {
            foreach (var source in input.Entries.OrderBy(entry => entry.FullName, StringComparer.Ordinal))
            {
                var target = output.CreateEntry(source.FullName, CompressionLevel.SmallestSize);
                target.LastWriteTime = FixedTimestamp;
                target.ExternalAttributes = 0;
                using var sourceStream = source.Open();
                using var targetStream = target.Open();
                sourceStream.CopyTo(targetStream);
            }
        }

        NormalizeZipHeaders(outputPath);
    }

    private static void AuditAssembly(
        string name,
        byte[] bytes,
        IReadOnlyList<string> forbiddenTerms)
    {
        using var stream = new MemoryStream(bytes, false);
        using var peReader = new PEReader(stream);
        if (!peReader.HasMetadata)
            throw new PrivacyException("A DLL is not a managed assembly.");

        var certificate = peReader.PEHeaders.PEHeader?.CertificateTableDirectory;
        if (certificate is { Size: > 0 })
            throw new PrivacyException("Package contains an Authenticode certificate.");

        foreach (var entry in peReader.ReadDebugDirectory())
        {
            if (entry.Type != DebugDirectoryEntryType.Reproducible)
                throw new PrivacyException("Debug metadata is not allowed.");
        }

        var reader = peReader.GetMetadataReader();
        // Symbol names and assembly attributes remain strict substring checks.
        var stringHeapSize = reader.GetHeapSize(HeapIndex.String);
        for (var handle = MetadataTokens.StringHandle(1);
             !handle.IsNil && MetadataTokens.GetHeapOffset(handle) < stringHeapSize;
             handle = reader.GetNextHandle(handle))
            ScanText("Metadata", reader.GetString(handle), forbiddenTerms);

        // Parse literals separately so heap length bytes cannot obscure boundaries.
        // Ordinary words can contain a short identifier without identifying a person.
        var userHeapSize = reader.GetHeapSize(HeapIndex.UserString);
        for (var handle = MetadataTokens.UserStringHandle(1);
             !handle.IsNil && MetadataTokens.GetHeapOffset(handle) < userHeapSize;
             handle = reader.GetNextHandle(handle))
            ScanText("Literal", reader.GetUserString(handle), forbiddenTerms, wholeIdentifiers: true);

        var assembly = reader.GetAssemblyDefinition();
        var assemblyName = reader.GetString(assembly.Name);
        if ((peReader.PEHeaders.CorHeader!.Flags & CorFlags.StrongNameSigned) != 0 ||
            (!assembly.PublicKey.IsNil && reader.GetBlobBytes(assembly.PublicKey).Length > 0))
            throw new PrivacyException("Assembly signing identities are not allowed.");

        foreach (var attributeHandle in assembly.GetCustomAttributes())
        {
            var attribute = reader.GetCustomAttribute(attributeHandle);
            ScanStrings("Assembly attribute", reader.GetBlobBytes(attribute.Value), forbiddenTerms);
            var typeName = GetAttributeTypeName(reader, attribute.Constructor);
            var blob = reader.GetBlobReader(attribute.Value);
            if (blob.RemainingBytes < 2 || blob.ReadUInt16() != 1)
                continue;

            switch (typeName)
            {
                case "System.Reflection.AssemblyMetadataAttribute":
                    {
                        var key = blob.ReadSerializedString() ?? string.Empty;
                        var value = blob.ReadSerializedString() ?? string.Empty;
                        ScanText($"{name} assembly metadata", key, forbiddenTerms);
                        ScanText($"{name} assembly metadata", value, forbiddenTerms);
                        if (key.Equals("RepositoryUrl", StringComparison.OrdinalIgnoreCase))
                            throw new PrivacyException("Package contains a repository assembly attribute.");
                        break;
                    }
                case "System.Reflection.AssemblyInformationalVersionAttribute":
                    {
                        var value = blob.ReadSerializedString() ?? string.Empty;
                        ScanText($"{name} informational version", value, forbiddenTerms);
                        if (RevisionSuffixRegex().IsMatch(value))
                            throw new PrivacyException("Package contains a source revision in its version.");
                        break;
                    }
                case "System.Reflection.AssemblyCompanyAttribute":
                    {
                        var value = blob.ReadSerializedString() ?? string.Empty;
                        ScanText($"{name} company", value, forbiddenTerms);
                        if (value.Length > 0 && !value.Equals(assemblyName, StringComparison.Ordinal))
                            throw new PrivacyException("Package contains a non-project company value.");
                        break;
                    }
                case "System.Reflection.AssemblyCopyrightAttribute":
                    {
                        var value = blob.ReadSerializedString() ?? string.Empty;
                        if (value.Length > 0)
                            throw new PrivacyException("Package contains copyright identity metadata.");
                        break;
                    }
            }
        }

        foreach (var text in ExtractStrings(bytes))
        {
            if (text.Contains("RepositoryUrl", StringComparison.OrdinalIgnoreCase) ||
                text.Contains("SourceLink", StringComparison.OrdinalIgnoreCase) ||
                text.Contains(".pdb", StringComparison.OrdinalIgnoreCase))
            {
                throw new PrivacyException("Package contains build provenance text.");
            }
        }
    }

    private static string GetAttributeTypeName(MetadataReader reader, EntityHandle constructor)
    {
        EntityHandle typeHandle = constructor.Kind switch
        {
            HandleKind.MemberReference => reader.GetMemberReference((MemberReferenceHandle)constructor).Parent,
            HandleKind.MethodDefinition => reader.GetMethodDefinition((MethodDefinitionHandle)constructor).GetDeclaringType(),
            _ => default,
        };

        return typeHandle.Kind switch
        {
            HandleKind.TypeReference => JoinTypeName(reader, reader.GetTypeReference((TypeReferenceHandle)typeHandle)),
            HandleKind.TypeDefinition => JoinTypeName(reader, reader.GetTypeDefinition((TypeDefinitionHandle)typeHandle)),
            _ => string.Empty,
        };
    }

    private static string JoinTypeName(MetadataReader reader, TypeReference type) =>
        $"{reader.GetString(type.Namespace)}.{reader.GetString(type.Name)}";

    private static string JoinTypeName(MetadataReader reader, TypeDefinition type) =>
        $"{reader.GetString(type.Namespace)}.{reader.GetString(type.Name)}";

    private static void ScanStrings(string source, byte[] bytes, IReadOnlyList<string> forbiddenTerms,
        bool wholeIdentifiers = false)
    {
        foreach (var text in ExtractStrings(bytes))
            ScanText(source, text, forbiddenTerms, wholeIdentifiers);
    }

    private static IEnumerable<string> ExtractStrings(byte[] bytes)
    {
        // Decode complete strings, including Unicode names and identifiers shorter
        // than four characters. Both alignments and byte orders matter in binaries.
        yield return Encoding.UTF8.GetString(bytes);
        for (var offset = 0; offset < Math.Min(2, bytes.Length); offset++)
        {
            yield return Encoding.Unicode.GetString(bytes, offset, bytes.Length - offset);
            yield return Encoding.BigEndianUnicode.GetString(bytes, offset, bytes.Length - offset);
        }
    }

    private static void ScanJson(JsonElement element, IReadOnlyList<string> terms)
    {
        if (element.ValueKind == JsonValueKind.String)
            ScanText("JSON", element.GetString()!, terms);
        else if (element.ValueKind == JsonValueKind.Object)
            foreach (var property in element.EnumerateObject())
            {
                ScanText("JSON", property.Name, terms);
                ScanJson(property.Value, terms);
            }
        else if (element.ValueKind == JsonValueKind.Array)
            foreach (var item in element.EnumerateArray())
                ScanJson(item, terms);
    }

    private static void ScanText(string source, string text, IReadOnlyList<string> forbiddenTerms,
        bool wholeIdentifiers = false)
    {
        foreach (var term in forbiddenTerms)
        {
            var matches = text.Contains(term, StringComparison.OrdinalIgnoreCase);
            if (matches && wholeIdentifiers)
                matches = Regex.IsMatch(text,
                    @"(?<![\p{L}\p{N}])" + Regex.Escape(term) + @"(?![\p{L}\p{N}])",
                    RegexOptions.IgnoreCase | RegexOptions.CultureInvariant, TimeSpan.FromSeconds(2));
            if (matches)
                throw new PrivacyException("Package contains a forbidden identifier.");
        }

        if (UnixPathRegex().IsMatch(text) || WindowsPathRegex().IsMatch(text))
            throw new PrivacyException("Package contains an absolute filesystem path.");
        if (EmailRegex().IsMatch(text))
            throw new PrivacyException("Package contains an email address.");
        if (SecretRegex().IsMatch(text))
            throw new PrivacyException("Package contains text resembling a secret.");
    }

    private static string RequireString(JsonElement root, string propertyName)
    {
        if (!root.TryGetProperty(propertyName, out var property) ||
            property.ValueKind != JsonValueKind.String ||
            string.IsNullOrWhiteSpace(property.GetString()))
        {
            throw new PrivacyException("A required manifest field is missing.");
        }

        return property.GetString()!;
    }

    private static void NormalizeZipHeaders(string path)
    {
        var bytes = File.ReadAllBytes(path);
        var end = FindEndOfCentralDirectory(bytes);
        if (BinaryPrimitives.ReadUInt16LittleEndian(bytes.AsSpan(end + 20, 2)) != 0)
            throw new PrivacyException("Archive comments are not allowed.");

        var entries = BinaryPrimitives.ReadUInt16LittleEndian(bytes.AsSpan(end + 10, 2));
        var position = checked((int)BinaryPrimitives.ReadUInt32LittleEndian(bytes.AsSpan(end + 16, 4)));
        for (var index = 0; index < entries; index++)
        {
            RequireSignature(bytes, position, 0x02014B50);
            bytes[position + 5] = 0;
            bytes.AsSpan(position + 38, 4).Clear();

            var nameLength = BinaryPrimitives.ReadUInt16LittleEndian(bytes.AsSpan(position + 28, 2));
            var extraLength = BinaryPrimitives.ReadUInt16LittleEndian(bytes.AsSpan(position + 30, 2));
            var commentLength = BinaryPrimitives.ReadUInt16LittleEndian(bytes.AsSpan(position + 32, 2));
            if (extraLength != 0 || commentLength != 0)
                throw new PrivacyException("ZIP entry metadata could not be normalized.");

            var localOffset = checked((int)BinaryPrimitives.ReadUInt32LittleEndian(bytes.AsSpan(position + 42, 4)));
            RequireSignature(bytes, localOffset, 0x04034B50);
            if (BinaryPrimitives.ReadUInt16LittleEndian(bytes.AsSpan(localOffset + 28, 2)) != 0)
                throw new PrivacyException("Local ZIP extra fields are not allowed.");

            position += 46 + nameLength;
        }

        File.WriteAllBytes(path, bytes);
    }

    private static void AuditZipHeaders(string path)
    {
        var bytes = File.ReadAllBytes(path);
        var end = FindEndOfCentralDirectory(bytes);
        if (BinaryPrimitives.ReadUInt16LittleEndian(bytes.AsSpan(end + 20, 2)) != 0)
            throw new PrivacyException("The sanitized archive has a comment.");

        var entries = BinaryPrimitives.ReadUInt16LittleEndian(bytes.AsSpan(end + 10, 2));
        var position = checked((int)BinaryPrimitives.ReadUInt32LittleEndian(bytes.AsSpan(end + 16, 4)));
        for (var index = 0; index < entries; index++)
        {
            RequireSignature(bytes, position, 0x02014B50);
            if (bytes[position + 5] != 0)
                throw new PrivacyException("The sanitized archive exposes its creator OS.");
            if (BinaryPrimitives.ReadUInt32LittleEndian(bytes.AsSpan(position + 38, 4)) != 0)
                throw new PrivacyException("The sanitized archive exposes file attributes.");
            if (BinaryPrimitives.ReadUInt16LittleEndian(bytes.AsSpan(position + 30, 2)) != 0 ||
                BinaryPrimitives.ReadUInt16LittleEndian(bytes.AsSpan(position + 32, 2)) != 0)
            {
                throw new PrivacyException("The sanitized archive contains entry metadata.");
            }

            var nameLength = BinaryPrimitives.ReadUInt16LittleEndian(bytes.AsSpan(position + 28, 2));
            position += 46 + nameLength;
        }
    }

    private static int FindEndOfCentralDirectory(byte[] bytes)
    {
        var minimum = Math.Max(0, bytes.Length - 65_557);
        for (var index = bytes.Length - 22; index >= minimum; index--)
        {
            if (BinaryPrimitives.ReadUInt32LittleEndian(bytes.AsSpan(index, 4)) == 0x06054B50)
                return index;
        }

        throw new PrivacyException("ZIP central directory was not found.");
    }

    private static void RequireSignature(byte[] bytes, int offset, uint expected)
    {
        if (offset < 0 || offset + 4 > bytes.Length ||
            BinaryPrimitives.ReadUInt32LittleEndian(bytes.AsSpan(offset, 4)) != expected)
        {
            throw new PrivacyException("Malformed ZIP structure.");
        }
    }

    [GeneratedRegex(@"(?i)(?:^|[^a-z0-9])/(?:home|root|users|tmp|var/folders|mnt|workspace|work)/[^\s\0\""']+")]
    private static partial Regex UnixPathRegex();

    [GeneratedRegex(@"(?i)(?:\b[a-z]:[\\/]|\\\\[^\s\\/]+[\\/])[^\s\0\""']+")]
    private static partial Regex WindowsPathRegex();

    [GeneratedRegex(@"(?i)\b[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+\b")]
    private static partial Regex EmailRegex();

    [GeneratedRegex(@"(?i)(?:github_pat_|ghp_|glpat-|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----)")]
    private static partial Regex SecretRegex();

    [GeneratedRegex(@"\+[0-9a-fA-F]{7,64}$")]
    private static partial Regex RevisionSuffixRegex();
}
