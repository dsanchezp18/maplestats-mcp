package io.danielstats.maplestats;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.TreeMap;

/** Results kept as files, so that a do-file runs again without the server. */
public final class Cache {
    public final Path file;
    private final String tool;
    private final String server;
    private final Map<String, Object> options;

    /** The file for a call: one name for the same server, tool and options, whatever their order. */
    public Cache(Path folder, String server, String tool, Map<String, String> options) {
        this.server = server;
        this.tool = tool;
        this.options = new TreeMap<>(options);
        String call = server + "\n" + tool + "\n" + Json.write(this.options);
        file = folder.resolve(tool.replaceAll("[^A-Za-z0-9_]", "_") + "_" + hash(call) + ".json");
    }

    private static String hash(String text) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(text.getBytes(StandardCharsets.UTF_8));
            StringBuilder out = new StringBuilder();
            for (int i = 0; i < 6; i++) {
                out.append(String.format("%02x", digest[i]));
            }
            return out.toString();
        } catch (NoSuchAlgorithmException error) {
            throw new IllegalStateException(error);
        }
    }

    /** The saved call: its arguments and payload; null when there is none. */
    public Map<String, Object> read() throws IOException {
        if (!Files.exists(file)) {
            return null;
        }
        Map<String, Object> saved;
        try {
            saved = Json.object(Json.parse(Files.readString(file)));
        } catch (IllegalArgumentException | java.nio.charset.CharacterCodingException error) {
            saved = Map.of();
        }
        if (!server.equals(saved.get("server")) || !tool.equals(saved.get("tool"))
                 || !Json.write(options).equals(Json.write(saved.get("options")))) {
            throw new MapleStatsException(MapleStatsException.TOOL, Text.of(
                    file + " is not a result saved by this command; delete it, or use cache(folder, replace)",
                    file + " n'est pas un résultat enregistré par cette commande; supprimez-le ou utilisez"
                            + " cache(dossier, replace)"));
        }
        return saved;
    }

    /** Writes beside the file and then renames, so a stopped run leaves no half file. */
    public void write(Map<String, Object> arguments, String payload) throws IOException {
        Map<String, Object> saved = new LinkedHashMap<>();
        saved.put("maplestats", Client.VERSION);
        saved.put("server", server);
        saved.put("tool", tool);
        saved.put("options", options);
        saved.put("arguments", arguments);
        String head = Json.write(saved);
        String text = head.substring(0, head.length() - 1) + ", \"payload\": " + payload + "}\n";
        Files.createDirectories(file.getParent());
        Path part = Files.createTempFile(file.getParent(), file.getFileName().toString(), ".part");
        Files.write(part, text.getBytes(StandardCharsets.UTF_8));
        Files.move(part, file, StandardCopyOption.REPLACE_EXISTING);
    }
}
