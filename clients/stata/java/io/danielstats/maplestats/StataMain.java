package io.danielstats.maplestats;

import com.stata.sfi.Characteristic;
import com.stata.sfi.Data;
import com.stata.sfi.Macro;
import com.stata.sfi.Missing;
import com.stata.sfi.SFIToolkit;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.InvalidPathException;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * What maplestats.ado calls through javacall: one method per subcommand.
 *
 * <p>Input comes from the calling program's local macros and results go back the same way (names
 * starting with ms_), so no text passes through a command line and its quoting. This is the only
 * class that needs Stata's sfi-api.jar.
 */
public final class StataMain {
    private static final int MAX_STR = 2045;
    private static final int MAX_CHAR = 67784;

    // Longer text shows cut in list and browse; the values keep their full length.
    private static final int MAX_DISPLAY = 24;

    // Kept between commands, so that a do-file opens one session and reads each schema once.
    private static Client client = null;

    private StataMain() {}

    private interface Command {
        void run() throws IOException;
    }

    private static int guarded(Command command) {
        try {
            command.run();
            return 0;
        } catch (MapleStatsException error) {
            // As is: a server's message may hold braces, which are SMCL to Stata.
            SFIToolkit.error(error.getMessage() + "\n", true);

            // The next command starts afresh, with the proxy settings as they are then.
            if (error.rc == MapleStatsException.CONNECTION) {
                client = null;
            }
            return error.rc;
        } catch (IOException | InvalidPathException error) {
            SFIToolkit.errorln("could not write the file: " + error.getMessage());
            return 603;
        } catch (RuntimeException error) {
            SFIToolkit.errorln("maplestats: unexpected error: " + error);
            return SFIToolkit.RC_GENERAL_EXCEPTION;
        }
    }

    private static String local(String name) {
        return Json.text(Macro.getLocal(name));
    }

    /** A setting from a Stata global, else from the environment, else the default. */
    private static String setting(String name, String fallback) {
        String global = Json.text(Macro.getGlobal(name)).trim();
        String environment = Json.text(System.getenv(name)).trim();
        return !global.isEmpty() ? global : !environment.isEmpty() ? environment : fallback;
    }

    private static Client client() {
        String url = setting("MAPLESTATS_URL", Client.DEFAULT_URL);
        String token = setting("MAPLESTATS_TOKEN", "");
        if (client == null || !client.url.equals(url) || !client.token.equals(token)) {
            SFIToolkit.loadStataProxySettings();
            client = new Client(url, token, () -> SFIToolkit.pollnow() != 0);
        }
        return client;
    }

    // Display -------------------------------------------------------------------

    /** Text from the server with SMCL's braces escaped, on one line. */
    private static String plain(Object value) {
        String text = Json.text(value).replaceAll("\\s+", " ").trim();
        return text.replace("{", "\u0001").replace("}", "{c )-}").replace("\u0001", "{c -(}");
    }

    private static void paragraph(int indent, String smcl) {
        SFIToolkit.displayln("{p " + indent + " " + indent + " 2}" + smcl + "{p_end}");
    }

    private static String describeLink(String tool) {
        return tool.matches("[a-z0-9_]+") ? "{stata maplestats describe " + tool + ":" + tool + "}" : plain(tool);
    }

    // Subcommands ----------------------------------------------------------------

    public static int search(String[] args) {
        return guarded(() -> {
            List<Object> found = client().search(Options.unquote(local("query")), "brief");
            List<String> names = new ArrayList<>();
            for (Object item : found) {
                Map<String, Object> tool = Json.object(item);
                names.add(Json.text(tool.get("name")));
                SFIToolkit.displayln("");
                paragraph(0, describeLink(Json.text(tool.get("name"))));
                paragraph(4, plain(tool.get("description")));
            }
            if (found.isEmpty()) {
                SFIToolkit.displayln("(no tool matches)");
            }
            Macro.setLocal("ms_tools", String.join(" ", names));
            Macro.setLocal("ms_n", String.valueOf(found.size()));
        });
    }

    public static int describe(String[] args) {
        return guarded(() -> {
            Map<String, Object> tool = client().describe(local("tool"));
            Map<String, Object> schema = Json.object(tool.get("inputSchema"));
            List<Object> required = Json.array(schema.get("required"));
            SFIToolkit.displayln("");
            paragraph(0, "{bf:" + plain(tool.get("name")) + "}");

            // The keyword lines that end a description are there for the server's search.
            String description = Json.text(tool.get("description")).split("\n\\s*Keywords:")[0];
            for (String part : description.split("\n\\s*\n")) {
                paragraph(4, plain(part));
            }
            SFIToolkit.displayln("");
            SFIToolkit.displayln("Options:");
            Json.object(schema.get("properties")).forEach((name, value) -> {
                Map<String, Object> property = Json.object(value);
                String detail = kind(property, schema);
                if (required.contains(name)) {
                    detail += ", required";
                } else if (property.get("default") != null) {
                    detail += ", default " + Json.text(property.get("default"));
                }
                String meaning = Json.text(property.get("description"));
                paragraph(4, "{bf:" + plain(name) + "()} " + plain(detail)
                        + (meaning.isEmpty() ? "" : ". " + plain(meaning)));
            });
            Macro.setLocal("ms_options", String.join(" ", Json.object(schema.get("properties")).keySet()));
            Macro.setLocal("ms_required", String.join(" ", strings(required)));
        });
    }

    /** What an argument accepts, in words: "list of string", "one of en, fr". */
    private static String kind(Map<String, Object> property, Map<String, Object> schema) {
        List<String> kinds = new ArrayList<>();
        for (Map<String, Object> variant : Options.variants(property, schema)) {
            String type = Json.text(variant.get("type"));
            if (variant.get("enum") instanceof List) {
                kinds.add("one of " + String.join(", ", strings(Json.array(variant.get("enum")))));
            } else if (type.equals("array")) {
                String items = kind(Json.object(variant.get("items")), schema);
                kinds.add("list" + (items.isEmpty() ? "" : " of " + items));
            } else if (type.equals("object")) {
                Set<String> keys = Json.object(variant.get("properties")).keySet();
                kinds.add("JSON object" + (keys.isEmpty() ? "" : " with " + String.join(", ", keys)));
            } else if (!type.equals("null") && !type.isEmpty()) {
                kinds.add(type);
            }
        }
        boolean either = kinds.contains("string") && kinds.stream().anyMatch(kind -> kind.startsWith("list"));
        return String.join(" or ", kinds) + (either ? " (several: put quotes around each)" : "");
    }

    private static List<String> strings(List<Object> values) {
        List<String> out = new ArrayList<>();
        values.forEach(value -> out.add(Json.text(value)));
        return out;
    }

    public static int get(String[] args) {
        return guarded(() -> {
            String tool = local("tool");
            Map<String, Object> arguments = client().arguments(tool, local("options"));
            Object payload = Tidy.resolveSharedNotes(client().run(tool, arguments));
            List<String> failed = failed(payload);
            Tidy.Rows result = Tidy.rows(payload);
            List<String> citations = Tidy.citations(payload);

            Frame frame = new Frame(result.rows);
            if (frame.rows == 0 || frame.columns.isEmpty()) {
                throw new MapleStatsException(2000, "no observations: " + tool + " found nothing for these options");
            }
            if (frame.columns.size() > Data.getMaxVars()) {
                throw new MapleStatsException(900, "the result has " + frame.columns.size()
                        + " variables, more than maxvar allows; see help set_maxvar");
            }

            // Only now, with rows that fit in hand, does the dataset in memory go.
            SFIToolkit.executeCommand("clear", false);
            load(frame);
            Map<String, Object> provenance = Tidy.provenance(payload);
            document(tool, arguments, citations, failed, provenance);

            Macro.setLocal("ms_n", String.valueOf(frame.rows));
            Macro.setLocal("ms_k", String.valueOf(frame.columns.size()));
            Macro.setLocal("ms_citation", String.join("; ", citations.subList(0, Math.min(100, citations.size()))));
            Macro.setLocal("ms_n_citations", String.valueOf(citations.size()));
            Macro.setLocal("ms_arguments", Json.write(arguments));
            Macro.setLocal("ms_left_out", Json.write(result.leftOut));
            Macro.setLocal("ms_licence", Json.text(provenance.get("licence")));
            Macro.setLocal("ms_limits", Json.text(provenance.get("limits")));
            Macro.setLocal("ms_n_failed", String.valueOf(failed.size()));
            SFIToolkit.displayln("(" + frame.rows + " observations, " + frame.columns.size()
                    + " variables from " + plain(tool) + ")");
            for (String citation : citations.subList(0, Math.min(3, citations.size()))) {
                paragraph(0, plain(citation));
            }
            if (citations.size() > 3) {
                SFIToolkit.displayln("(" + (citations.size() - 3) + " more citations: type {stata notes})");
            }
            for (String series : failed) {
                paragraph(0, "{err:Not returned: " + plain(series) + "}");
            }
            if (provenance.get("limits") != null) {
                paragraph(0, "Limits: " + plain(provenance.get("limits")));
            }
            if (!Json.array(provenance.get("caveats")).isEmpty()) {
                SFIToolkit.displayln("(cautions on using these data: type {stata notes})");
            }
        });
    }

    /**
     * The series a call asked for and did not get, taken out of the result.
     *
     * <p>Left in, they would be the rows when they outnumber the series that came back.
     */
    private static List<String> failed(Object payload) {
        List<String> out = new ArrayList<>();
        Object listed = Json.object(payload).get("failed");
        for (Object item : Json.array(listed)) {
            Map<String, Object> series = Json.object(item);
            if (series.containsKey("reason")) {
                List<String> parts = new ArrayList<>();
                series.forEach((key, value) -> {
                    if (!key.equals("reason")) {
                        parts.add(key + " " + Json.text(value));
                    }
                });
                out.add(String.join(", ", parts) + ": " + Json.text(series.get("reason")));
            }
        }
        if (!out.isEmpty()) {
            Json.object(payload).remove("failed");
            if (Json.object(payload).values().stream().noneMatch(v -> v instanceof List && !Json.array(v).isEmpty())) {
                throw new MapleStatsException(MapleStatsException.TOOL, "nothing was returned: " + String.join("; ", out));
            }
        }
        return out;
    }

    private static void failOn(int rc, String what) {
        if (rc != 0) {
            throw new MapleStatsException(rc, "could not " + what);
        }
    }

    private static void load(Frame frame) {
        failOn(Data.setObsTotal(frame.rows), "make room for " + frame.rows + " observations");
        for (Frame.Column column : frame.columns) {
            int width = 1;
            for (Object value : column.values) {
                if (!column.numeric && value != null) {
                    width = Math.max(width, ((String) value).getBytes(StandardCharsets.UTF_8).length);
                }
            }
            boolean strL = width > MAX_STR;
            failOn(column.numeric ? Data.addVarDouble(column.name)
                    : strL ? Data.addVarStrL(column.name)
                    : Data.addVarStr(column.name, width), "add the variable " + column.name);
            int index = Data.getVarIndex(column.name);
            Data.setVarLabel(index, column.source);
            if (column.numeric) {
                Data.setVarFormat(index, "%12.0g");
            }
            if (width > MAX_DISPLAY) {
                Data.setVarFormat(index, "%" + MAX_DISPLAY + "s");
            }
            for (int row = 0; row < frame.rows; row++) {
                Object value = column.values.get(row);
                failOn(column.numeric
                        ? Data.storeNum(index, row + 1L, value == null ? Missing.getValue() : (Double) value)
                        : Data.storeStr(index, row + 1L, Json.text(value)), "fill the variable " + column.name);
            }
        }
        Data.updateModified();
    }

    /** The source, as dataset notes and characteristics that `save` keeps. */
    private static void document(
            String tool, Map<String, Object> arguments, List<String> citations, List<String> failed,
            Map<String, Object> provenance) {
        List<String> notes = new ArrayList<>(citations);
        notes.add("Fetched with maplestats " + Client.VERSION + ": " + tool + " " + Json.write(arguments)
                + ", " + Json.text(provenance.get("queried_at")));
        if (provenance.get("licence") != null) {
            notes.add("Licence: " + provenance.get("licence"));
        }
        failed.forEach(series -> notes.add("Not returned: " + series));
        if (provenance.get("limits") != null) {
            notes.add("Limits: " + provenance.get("limits"));
        }
        Json.array(provenance.get("caveats")).forEach(caveat -> notes.add("Caution: " + Json.text(caveat)));
        Characteristic.setDtaChar("note0", String.valueOf(notes.size()));
        for (int i = 0; i < notes.size(); i++) {
            // `notes` stops with r(132) on a backtick, which opens a macro in Stata.
            Characteristic.setDtaChar("note" + (i + 1), notes.get(i).replace('`', '\''));
        }
        Characteristic.setDtaChar("maplestats_tool", tool);
        Characteristic.setDtaChar("maplestats_arguments", Json.write(arguments));
        String source = Json.write(provenance);
        if (source.getBytes(StandardCharsets.UTF_8).length <= MAX_CHAR) {
            Characteristic.setDtaChar("maplestats_provenance", source);
        }
    }

    public static int plan(String[] args) {
        return guarded(() -> {
            String lang = local("lang").isEmpty() ? "en" : local("lang");
            Map<String, Object> plan = client().plan(Options.unquote(local("query")), lang);
            List<String> tools = new ArrayList<>();
            for (Object topic : Json.array(plan.get("topics"))) {
                steps(Json.object(topic).get("label"), Json.object(topic), tools);
            }
            for (Object place : Json.array(plan.get("places"))) {
                steps(Json.object(place).get("place"), Json.object(place), tools);
            }
            if (tools.isEmpty()) {
                for (Object step : Json.array(plan.get("fallback_steps"))) {
                    step(Json.object(step), tools);
                }
            }
            if (plan.get("out_of_scope") != null) {
                SFIToolkit.displayln("");
                Object reason = plan.get("out_of_scope");
                paragraph(0, plain(reason instanceof String ? reason : Json.write(reason)));
            }
            Macro.setLocal("ms_tools", String.join(" ", tools));
        });
    }

    private static void steps(Object heading, Map<String, Object> group, List<String> tools) {
        SFIToolkit.displayln("");
        paragraph(0, "{bf:" + plain(heading) + "}");
        for (Object step : Json.array(group.get("steps"))) {
            step(Json.object(step), tools);
        }
        for (Object caveat : Json.array(group.get("caveats"))) {
            paragraph(4, "Note: " + plain(caveat));
        }
    }

    private static void step(Map<String, Object> step, List<String> tools) {
        String tool = Json.text(step.get("tool"));
        tools.add(tool);
        paragraph(4, describeLink(tool) + ": " + plain(step.get("purpose")));
        if (step.get("call") != null) {
            paragraph(8, plain(command(tool, Json.text(step.get("call")))));
        }
    }

    /** A first call as the server suggests it, written as a maplestats command. */
    private static String command(String tool, String call) {
        // A placeholder such as <ids> stands bare in some calls, which is not JSON.
        String json = call.replaceAll("(?<=[:,\\[] ?)<[^<>\"]*>", "\"$0\"");
        try {
            return "maplestats get " + tool + Options.write(Json.object(Json.parse(json)));
        } catch (IllegalArgumentException error) {
            return call;
        }
    }

    public static int code(String[] args) {
        return guarded(() -> {
            String tool = local("tool");
            Map<String, Object> arguments = client().arguments(tool, local("options"));
            Map<String, Object> result = client().code(tool, arguments, local("language"));
            List<Object> scripts = Json.array(result.get("scripts"));
            if (scripts.isEmpty()) {
                throw new MapleStatsException(MapleStatsException.TOOL, "the server returned no script");
            }
            output(Json.text(Json.object(scripts.get(0)).get("code")));
            if (!Json.text(result.get("method")).isEmpty()) {
                paragraph(0, "Method: " + plain(result.get("method")));
            }
            for (Object note : Json.array(result.get("notes"))) {
                paragraph(0, "Note: " + plain(note));
            }
            Macro.setLocal("ms_source_url", Json.text(result.get("source_url")));
            Macro.setLocal("ms_method", Json.text(result.get("method")));
            Macro.setLocal("ms_packages",
                    String.join(" ", strings(Json.array(Json.object(scripts.get(0)).get("packages")))));
            if (!Json.array(Json.object(scripts.get(0)).get("packages")).isEmpty()) {
                paragraph(0, "The script needs " + plain(String.join(", ",
                        strings(Json.array(Json.object(scripts.get(0)).get("packages"))))));
            }
        });
    }

    public static int raw(String[] args) {
        return guarded(() -> {
            String tool = local("tool");
            output(Json.write(client().run(tool, client().arguments(tool, local("options")))) + "\n");
        });
    }

    /** Writes the text to the file in saving(), or to the Results window. */
    private static void output(String text) throws IOException {
        String file = local("filename");
        if (file.isEmpty()) {
            for (String line : text.split("\n", -1)) {
                SFIToolkit.displayln(line, true);
            }
            return;
        }

        // Java's own working directory is not the one Stata's cd changes.
        Path path = Paths.get(SFIToolkit.getWorkingDir()).resolve(SFIToolkit.processTildePath(file));
        Files.write(path, text.getBytes(StandardCharsets.UTF_8));
        SFIToolkit.displayln("(saved to " + plain(file) + ")");
    }
}
