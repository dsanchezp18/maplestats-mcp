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
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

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

    // The server's words for rows it left out, in either language.
    private static final Pattern CUT = Pattern.compile(
            "Trimmed to fit|Returned the most recent|cut at|Réponse réduite|Seules les", Pattern.CASE_INSENSITIVE);

    // Kept between commands, so that a do-file opens one session and reads each schema once.
    private static Client client = null;

    private StataMain() {}

    private interface Command {
        void run() throws IOException;
    }

    private static int guarded(Command command) {
        try {
            Text.french = language().equals("fr");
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
            SFIToolkit.errorln(Text.of("could not read or write the file: ", "impossible de lire ou d'écrire le fichier : ")
                    + error.getMessage());
            return 603;
        } catch (RuntimeException error) {
            SFIToolkit.errorln(Text.of("maplestats: unexpected error: ", "maplestats : erreur inattendue : ") + error);
            return SFIToolkit.RC_GENERAL_EXCEPTION;
        }
    }

    /** lang() of this command, else the MAPLESTATS_LANG setting, else English. */
    private static String language() {
        String given = local("lang");
        if (given.isEmpty()) {
            given = Options.unquote(Json.text(Options.parse(local("options")).get("lang")));
        }
        return given.isEmpty() ? setting("MAPLESTATS_LANG", "en") : given;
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
                SFIToolkit.displayln(Text.of("(no tool matches)", "(aucun outil trouvé)"));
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
            SFIToolkit.displayln(Text.of("Options:", "Options :"));
            Json.object(schema.get("properties")).forEach((name, value) -> {
                Map<String, Object> property = Json.object(value);
                String detail = kind(property, schema);
                if (required.contains(name)) {
                    detail += Text.of(", required", ", requise");
                } else if (property.get("default") != null) {
                    detail += Text.of(", default ", ", par défaut ") + Json.text(property.get("default"));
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
                kinds.add(Text.of("one of ", "une valeur parmi ") + String.join(", ", strings(Json.array(variant.get("enum")))));
            } else if (type.equals("array")) {
                String items = kind(Json.object(variant.get("items")), schema);
                kinds.add(Text.of("list", "liste") + (items.isEmpty() ? "" : Text.of(" of ", " de ") + items));
            } else if (type.equals("object")) {
                Set<String> keys = Json.object(variant.get("properties")).keySet();
                kinds.add(Text.of("JSON object", "objet JSON") + (keys.isEmpty() ? "" : Text.of(" with ", " avec ") + String.join(", ", keys)));
            } else if (!type.equals("null") && !type.isEmpty()) {
                kinds.add(type);
            }
        }
        boolean either = kinds.contains("string") && kinds.stream().anyMatch(kind -> kind.startsWith("list") || kind.startsWith("liste"));
        return String.join(Text.of(" or ", " ou "), kinds) + (either
                ? Text.of(" (several: put quotes around each)", " (s'il y en a plusieurs, mettez chaque élément entre guillemets)") : "");
    }

    private static List<String> strings(List<Object> values) {
        List<String> out = new ArrayList<>();
        values.forEach(value -> out.add(Json.text(value)));
        return out;
    }

    public static int get(String[] args) {
        return guarded(() -> {
            String tool = local("tool");
            Cache cache = cache(tool);
            Map<String, Object> saved = cache == null || !local("ms_cache_replace").isEmpty() ? null : cache.read();
            Map<String, Object> arguments = saved != null ? Json.object(saved.get("arguments"))
                    : client().arguments(tool, local("options"));
            Object answer = saved != null ? saved.get("payload") : client().run(tool, arguments);
            String keep = cache != null && saved == null ? Json.write(answer) : null;
            Object payload = Tidy.resolveSharedNotes(answer);
            List<String> failed = failed(payload);
            List<String> computed = new Computed(payload).notes;
            Tidy.Rows result = Tidy.rows(oneSeries(payload));
            List<String> citations = Tidy.citations(payload);

            Shape shape = new Shape(payload, result.rows, !local("allvars").isEmpty(), !local("wide").isEmpty());
            Frame frame = new Frame(shape.rows);
            if (local("rawdates").isEmpty()) {
                frame.convertDates(shape.frequency);
            }
            if (frame.rows == 0 || frame.columns.isEmpty()) {
                throw new MapleStatsException(2000, Text.of("no observations: " + tool + " found nothing for these options",
                        "aucune observation : " + tool + " n'a rien trouvé pour ces options"));
            }
            if (frame.columns.size() > Data.getMaxVars()) {
                throw new MapleStatsException(900, Text.of(
                        "the result has " + frame.columns.size()
                                + " variables, more than maxvar allows; see help set_maxvar",
                        "le résultat a " + frame.columns.size()
                                + " variables, soit plus que maxvar ne le permet; tapez help set_maxvar"));
            }

            if (keep != null) {
                cache.write(arguments, keep);
            }

            // Only now, with rows that fit in hand, does the dataset in memory go.
            SFIToolkit.executeCommand("clear", false);
            load(frame, shape);
            Map<String, Object> provenance = Tidy.provenance(payload);
            document(tool, arguments, citations, computed, shape.flags, failed, provenance);
            keepSources(Cite.sources(tool, payload, citations));
            Macro.setLocal("ms_found", String.join(" ", frame.named(Options.words(local("ms_ids")))));
            Macro.setLocal("ms_time", frame.time());
            Macro.setLocal("ms_panel", frame.panel());
            Macro.setLocal("ms_dropped", String.join(" ", Tidy.cleanNames(shape.dropped)));
            Macro.setLocal("ms_cache_file", cache == null ? "" : cache.file.toString());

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
                    + Text.of(" variables from ", " variables de ") + plain(tool) + ")");
            if (cache != null) {
                paragraph(0, saved == null
                        ? "(" + Text.of("saved to ", "enregistré dans ") + plain(cache.file) + ")"
                        : "(" + Text.of("read from ", "lu dans ") + plain(cache.file)
                                + Text.of(", fetched ", ", obtenu le ") + plain(provenance.get("queried_at")) + ")");
            }
            List<String> series = shape.seriesLines();
            series.subList(0, Math.min(10, series.size())).forEach(line -> paragraph(0, plain(line)));
            if (series.size() > 10) {
                SFIToolkit.displayln("(" + (series.size() - 10) + Text.of(" more series)", " autres séries)"));
            }
            if (shape.dropped.size() > 1 && local("wide").isEmpty()) {
                SFIToolkit.displayln("(" + shape.dropped.size() + Text.of(
                        " more variables: add the option allvars)", " autres variables : ajoutez l'option allvars)"));
            }
            for (String citation : citations.subList(0, Math.min(3, citations.size()))) {
                paragraph(0, plain(citation));
            }
            if (citations.size() > 3) {
                SFIToolkit.displayln("(" + (citations.size() - 3) + Text.of(" more citations: type {stata notes})", " autres citations : tapez {stata notes})"));
            }
            if (shape.mixed) {
                paragraph(0, "{err:" + Text.of(
                        "The series have different frequencies, so the time variable counts days."
                                + " Load each frequency by itself, or add frequency(quarterly).",
                        "Les séries n'ont pas la même fréquence : la variable de temps compte des jours."
                                + " Chargez chaque fréquence à part, ou ajoutez frequency(quarterly).") + "}");
            }
            computed.subList(0, Math.min(5, computed.size())).forEach(note -> paragraph(0, plain(note)));
            shape.flags.subList(0, Math.min(5, shape.flags.size())).forEach(
                    flag -> paragraph(0, Text.of("Quality flag, ", "Indicateur de qualité, ") + plain(flag)));
            for (String refused : failed) {
                paragraph(0, "{err:" + Text.of("Not returned: ", "Série non obtenue : ") + plain(refused) + "}");
            }
            if (provenance.get("limits") != null) {
                String limits = Text.of("Limits: ", "Limites : ") + plain(provenance.get("limits"));
                paragraph(0, isCut(provenance.get("limits")) ? "{err:" + limits + "}" : limits);
            }
            if (!Json.array(provenance.get("caveats")).isEmpty()) {
                SFIToolkit.displayln(Text.of("(cautions on using these data: type {stata notes})",
                        "(mises en garde sur ces données : tapez {stata notes})"));
            }
        });
    }

    /** Whether limits say that rows are missing, rather than state a tool's usual caps. */
    static boolean isCut(Object limits) {
        return CUT.matcher(Json.text(limits)).find();
    }

    /** A result that is one series, as the list of one that several come in. */
    static Object oneSeries(Object payload) {
        Map<String, Object> fields = Json.object(payload);
        if (!(fields.get("context") instanceof Map) || Json.array(fields.get("observations")).isEmpty()) {
            return payload;
        }
        return new LinkedHashMap<>(Map.of("series", new ArrayList<>(List.of(payload))));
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
                throw new MapleStatsException(MapleStatsException.TOOL, Text.of("nothing was returned: ", "aucune série obtenue : ") + String.join("; ", out));
            }
        }
        return out;
    }

    private static void failOn(int rc, String what) {
        if (rc != 0) {
            throw new MapleStatsException(rc, what);
        }
    }

    private static void load(Frame frame, Shape shape) {
        failOn(Data.setObsTotal(frame.rows), Text.of("could not make room for ", "impossible de réserver l'espace pour ")
                + frame.rows + " observations");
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
                    : Data.addVarStr(column.name, width), Text.of("could not add the variable ", "impossible d'ajouter la variable ") + column.name);
            int index = Data.getVarIndex(column.name);
            Data.setVarLabel(index, shape.labels.getOrDefault(column.source, column.source));
            if (shape.titles.containsKey(column.source)) {
                Characteristic.setVariableChar(column.name, "note0", "1");
                Characteristic.setVariableChar(column.name, "note1", shape.titles.get(column.source).replace('`', '\''));
            }
            if (column.numeric) {
                Data.setVarFormat(index, column.format == null ? "%12.0g" : column.format);
            }
            if (width > MAX_DISPLAY) {
                Data.setVarFormat(index, "%" + MAX_DISPLAY + "s");
            }
            for (int row = 0; row < frame.rows; row++) {
                Object value = column.values.get(row);
                failOn(column.numeric
                        ? Data.storeNum(index, row + 1L, value == null ? Missing.getValue() : (Double) value)
                        : Data.storeStr(index, row + 1L, Json.text(value)), Text.of("could not fill the variable ", "impossible de remplir la variable ") + column.name);
            }
        }
        Data.updateModified();
    }

    /** The file that keeps this call's result, or null without cache() or MAPLESTATS_CACHE. */
    private static Cache cache(String tool) {
        String folder = local("ms_cache").isEmpty() ? setting("MAPLESTATS_CACHE", "") : local("ms_cache");
        if (folder.isEmpty()) {
            return null;
        }
        Map<String, String> options = new LinkedHashMap<>(Options.parse(local("options")));
        if (Text.french) {
            options.put("lang", "fr");
        }
        return new Cache(resolve(folder), setting("MAPLESTATS_URL", Client.DEFAULT_URL), tool, options);
    }

    /** Characteristic number i of the sources: one holds some 67,000 bytes. */
    private static String part(int i) {
        return "maplestats_sources" + (i == 1 ? "" : String.valueOf(i));
    }

    private static void keepSources(List<Object> sources) {
        List<List<Object>> parts = new ArrayList<>();
        parts.add(new ArrayList<>());
        int size = 0;
        for (Object source : sources) {
            int bytes = Json.write(source).getBytes(StandardCharsets.UTF_8).length + 2;
            if (size + bytes > MAX_CHAR - 2 && size > 0) {
                parts.add(new ArrayList<>());
                size = 0;
            }
            parts.get(parts.size() - 1).add(source);
            size += bytes;
        }
        for (int i = 1; i <= parts.size(); i++) {
            Characteristic.setDtaChar(part(i), Json.write(parts.get(i - 1)));
        }
        for (int i = parts.size() + 1; !Json.text(Characteristic.getDtaChar(part(i))).isEmpty(); i++) {
            Characteristic.setDtaChar(part(i), "");
        }
    }

    private static List<Object> keptSources() {
        List<Object> sources = new ArrayList<>();
        for (int i = 1; !Json.text(Characteristic.getDtaChar(part(i))).isEmpty(); i++) {
            sources.addAll(Json.array(Json.parse(Characteristic.getDtaChar(part(i)))));
        }
        return sources;
    }

    /** The sources of the data in memory, for join() after they have been appended or merged. */
    public static int sources(String[] args) {
        return guarded(() -> Macro.setLocal("ms_sources", Json.write(keptSources())));
    }

    /** After append or merge: the sources of both datasets, for `maplestats cite`. */
    public static int join(String[] args) {
        return guarded(() -> keepSources(Cite.join(
                Json.array(Json.parse(local("ms_before"))), Json.array(Json.parse(local("ms_after"))))));
    }

    public static int cite(String[] args) {
        return guarded(() -> {
            List<Object> sources = keptSources();
            if (sources.isEmpty()) {
                throw new MapleStatsException(MapleStatsException.TOOL, Text.of(
                        "the data in memory were not loaded by maplestats get",
                        "les données en mémoire n'ont pas été chargées par maplestats get"));
            }
            output(local("bibtex").isEmpty() ? Cite.text(sources) : Cite.bibtex(sources));
            Macro.setLocal("ms_n", String.valueOf(sources.size()));
        });
    }

    /** The source, as dataset notes and characteristics that `save` keeps. */
    private static void document(
            String tool, Map<String, Object> arguments, List<String> citations, List<String> computed,
            List<String> flags, List<String> failed, Map<String, Object> provenance) {
        List<String> notes = new ArrayList<>(citations);
        notes.add(Text.of("Fetched with", "Obtenu avec") + " maplestats " + Client.VERSION + ": " + tool + " " + Json.write(arguments)
                + ", " + Json.text(provenance.get("queried_at")));
        if (provenance.get("licence") != null) {
            notes.add(Text.of("Licence: ", "Licence : ") + provenance.get("licence"));
        }
        notes.addAll(computed);
        flags.forEach(flag -> notes.add(Text.of("Quality flag, ", "Indicateur de qualité, ") + flag));
        failed.forEach(series -> notes.add("Not returned: " + series));
        if (provenance.get("limits") != null) {
            notes.add("Limits: " + provenance.get("limits"));
        }
        Json.array(provenance.get("caveats")).forEach(caveat -> notes.add(Text.of("Caution: ", "Mise en garde : ") + Json.text(caveat)));
        Characteristic.setDtaChar("note0", String.valueOf(notes.size()));
        for (int i = 0; i < notes.size(); i++) {
            // `notes` stops with r(132) on a backtick, which opens a macro in Stata, and
            // drops "$US", a global macro.
            Characteristic.setDtaChar("note" + (i + 1), notes.get(i).replace('`', '\'')
                    .replaceAll("\\$(?=[A-Za-z_{])", "\\$ "));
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
            String lang = Text.french ? "fr" : "en";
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
            paragraph(4, Text.of("Note: ", "Note : ") + plain(caveat));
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
                throw new MapleStatsException(MapleStatsException.TOOL, Text.of("the server returned no script", "le serveur n'a renvoyé aucun script"));
            }
            output(Json.text(Json.object(scripts.get(0)).get("code")));
            if (!Json.text(result.get("method")).isEmpty()) {
                paragraph(0, Text.of("Method: ", "Méthode : ") + plain(result.get("method")));
            }
            for (Object note : Json.array(result.get("notes"))) {
                paragraph(0, Text.of("Note: ", "Note : ") + plain(note));
            }
            Macro.setLocal("ms_source_url", Json.text(result.get("source_url")));
            Macro.setLocal("ms_method", Json.text(result.get("method")));
            Macro.setLocal("ms_packages",
                    String.join(" ", strings(Json.array(Json.object(scripts.get(0)).get("packages")))));
            if (!Json.array(Json.object(scripts.get(0)).get("packages")).isEmpty()) {
                paragraph(0, Text.of("The script needs ", "Modules requis par le script : ") + plain(String.join(", ",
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
            for (String line : text.stripTrailing().split("\n", -1)) {
                SFIToolkit.displayln(line, true);
            }
            return;
        }
        Files.write(resolve(file), text.getBytes(StandardCharsets.UTF_8));
        SFIToolkit.displayln("(" + Text.of("saved to ", "enregistré dans ") + plain(file) + ")");
    }

    /** A path as Stata reads it: from the folder `cd` set, with ~ as the home folder. */
    private static Path resolve(String file) {
        return Paths.get(SFIToolkit.getWorkingDir()).resolve(SFIToolkit.processTildePath(file));
    }
}
