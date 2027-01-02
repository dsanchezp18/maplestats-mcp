package io.danielstats.maplestats;

import com.stata.sfi.Characteristic;
import com.stata.sfi.Data;
import com.stata.sfi.Macro;
import com.stata.sfi.Missing;
import com.stata.sfi.SFIToolkit;
import com.stata.sfi.ValueLabel;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.InvalidPathException;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.function.Predicate;
import java.util.function.Supplier;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import java.util.stream.Stream;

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

    // The sentence that says a page was full, which is no longer so once every page is read.
    private static final Pattern CAPPED = Pattern.compile("^[^.]*(capped at|plafonnées? à|limitées? à)[^.]*(\\.|$)", Pattern.CASE_INSENSITIVE);

    // What a page says of its place among the rows: "showing rows 1 to 200 of 2120", with how to ask for more.
    private static final Pattern PLACE = Pattern.compile("(?<=^|[.;] )(?:(?:showing (?:rows|records)|lignes) [\\d,.\\s]+ (?:to|à) "
            + "[\\d,.\\s]+ (?:of|sur) [\\d,\\s]*\\d(?: correspondantes| matching(?: rows)?)?(?:[;,] page with [^.;]*)?"
            + "|(?:showing )?\\d[\\d,\\s]* (?:of|des) \\d[^.;]* (?:from offset|à partir de l'offset) \\d+"
            + "(?:\\s?; (?:raise|augmentez)[^.;]*)?"
            + "|(?:Returned the first|Seules les [\\d,\\s]+ premi[èe]re?s) [^.;]*(?:; (?:raise|add|page|narrow|augmentez|ajoutez|précisez)[^.;]*)?)"
            + "(?:\\.? *$|[.;] )", Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);

    // Kept between commands, so that a do-file opens one session and reads each schema once.
    private static Client client = null;

    private StataMain() {}

    private interface Command {
        void run() throws IOException;
    }

    // What guarded shows under an error: commands that a click runs.
    private static Runnable after;

    private static String megabytes(long size) {
        return String.format(Text.french ? Locale.FRENCH : Locale.ENGLISH, "%.1f", size / 1e6) + Text.of(" MB", " Mo");
    }

    private static int guarded(Command command) {
        try {
            after = null;
            Text.french = language().equals("fr");
            command.run();
            return 0;
        } catch (MapleStatsException error) {
            // As is: a server's message may hold braces, which are SMCL to Stata.
            SFIToolkit.error(error.getMessage() + "\n", true);
            if (after != null) {
                after.run();
                after = null;
            }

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
        String given = local("lang").replaceAll("^lang\\((.*)\\)$", "$1");
        if (given.isEmpty()) {
            given = Options.unquote(Json.text(Options.parse(local("options")).get("lang")));
        }
        String lang = (given.isEmpty() ? setting("MAPLESTATS_LANG", "en") : given).toLowerCase(java.util.Locale.ROOT);
        if (!lang.equals("en") && !lang.equals("fr") && !lang.equals("all")) {
            throw new MapleStatsException(MapleStatsException.SYNTAX, (given.isEmpty() ? "MAPLESTATS_LANG" : "option lang()") + ": "
                    + lang + " is not en or fr" + (local("ms_script").isEmpty() ? "" : "; the script's language goes in script()"));
        }
        return lang;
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

    /**
     * A local the .ado expands. Stata expands what a macro holds again, so a backtick or a $name from the
     * server or a saved file would run as code, such as `=filewrite(...)'.
     */
    private static void result(String name, String value) {
        Macro.setLocal(name, inert(value));
    }

    private static String inert(String text) {
        return text.replace('`', '\'').replaceAll("\\$(?=[A-Za-z_{])", "\\$ ");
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
        return tool.matches("[a-z0-9_]+") ? "{stata maplestats describe " + tool + asked(",") + ":" + tool + "}" : plain(tool);
    }

    // Subcommands ----------------------------------------------------------------

    public static int search(String[] args) {
        return guarded(() -> {
            List<Object> found = client().search(Options.unquote(local("query")), "brief");
            List<String> names = new ArrayList<>();
            for (Object item : found) {
                Map<String, Object> tool = Json.object(item);
                if (Json.text(tool.get("name")).matches("[a-z0-9_]+")) {
                    names.add(Json.text(tool.get("name")));
                }
                SFIToolkit.displayln("");
                paragraph(0, describeLink(Json.text(tool.get("name"))));
                paragraph(4, plain(tool.get("description")));
            }
            if (found.isEmpty()) {
                SFIToolkit.displayln(Text.of("(no tool matches)", "(aucun outil trouvé)"));
            }
            String words = Options.unquote(local("query"));
            if (words.matches("[\\p{L}0-9 .'-]+")) {
                SFIToolkit.displayln("");
                paragraph(0, Text.of("(these are tools; for tables and series: ",
                        "(ce sont des outils ; pour des tableaux et des séries : ")
                        + "{stata maplestats find " + words + asked(",") + ":maplestats find " + words + asked(",") + "})");
            }
            result("ms_tools", String.join(" ", names));
            Macro.setLocal("ms_n", String.valueOf(found.size()));
        });
    }

    /** Series and tables whose names hold the words, each with the command that opens it. */
    public static int find(String[] args) {
        return guarded(() -> {
            String words = Options.unquote(local("query"));
            String lang = Text.french ? "fr" : "en";
            List<String> tables = new ArrayList<>();
            List<String> series = new ArrayList<>();

            // A headline names the table most people want, which a search of titles can miss. One a table.
            Map<String, String> headlines = new LinkedHashMap<>();
            for (Object item : listed("statcan_indicators_get_indicators", "indicators", Map.of("query", words, "lang", lang))) {
                Map<String, Object> indicator = Json.object(item);
                String table = Table.number(Json.text(indicator.get("source_table")));
                if (table.matches("[0-9-]{13}")) {
                    headlines.putIfAbsent(table,
                            Json.text(indicator.get("title")) + ", " + Json.text(indicator.get("geo_name")) + ", "
                                    + Json.text(indicator.get("reference_period"))
                                    + (Json.text(indicator.get("value")).isEmpty() ? ""
                                            : Text.of(": ", " : ") + Json.text(indicator.get("value"))));
                }
            }
            heading(headlines.isEmpty(), Text.of("Headline figures and their tables", "Principaux chiffres et leurs tableaux"));
            headlines.entrySet().stream().limit(5).forEach(entry -> {
                String table = entry.getKey();
                tables.add(table);
                paragraph(4, tableLink(table) + "  " + plain(entry.getValue()));
            });

            List<Object> cubes = listed("wds_search_cubes", "cubes", Map.of("query", words, "limit", 10L, "lang", lang));
            heading(cubes.isEmpty(), Text.of("Statistics Canada tables", "Tableaux de Statistique Canada"));
            for (Object item : cubes) {
                Map<String, Object> cube = Json.object(item);
                String table = Table.number(Json.text(cube.get("product_id")));
                if (!table.matches("[0-9-]{13}")) {
                    continue;
                }
                tables.add(table);
                paragraph(4, tableLink(table) + "  " + plain(cube.get("cube_title_" + lang)) + " ("
                        + Table.month(cube.get("cube_start_date")) + Text.of(" to ", " à ") + Table.month(cube.get("cube_end_date"))
                        + (Boolean.TRUE.equals(cube.get("archived")) ? Text.of(", archived", ", archivé") : "") + ")");
            }

            List<Object> bank = new ArrayList<>(listed("boc_search_series", "series", Map.of("query", words, "limit", 30L, "lang", lang)));
            bank.removeIf(item -> "discontinued".equals(Json.object(item).get("status")));

            // Series made for one chart in a report (MPR_2026M10_..., SABA_...) go last.
            bank.sort(Comparator.comparing(item -> Json.text(Json.object(item).get("name")).matches("[A-Z]+_.*")));
            heading(bank.isEmpty(), Text.of("Bank of Canada series", "Séries de la Banque du Canada"));
            for (Object item : bank.subList(0, Math.min(10, bank.size()))) {
                Map<String, Object> one = Json.object(item);
                String name = Json.text(one.get("name"));
                if (!name.matches("[A-Za-z0-9_.]+")) {
                    continue;
                }
                series.add(name);
                paragraph(4, "{stata maplestats boc " + name + ":" + name + "}"
                        + "  " + plain(one.get("label")) + (name.matches("FXA[A-Z]{6}") ? Text.of(", annual", ", annuel")
                                : name.matches("FXM[A-Z]{6}") ? Text.of(", monthly", ", mensuel")
                                : name.matches("FX[A-Z]{6}") ? Text.of(", daily", ", quotidien") : ""));
            }
            SFIToolkit.displayln("");
            if (tables.isEmpty() && series.isEmpty()) {
                paragraph(0, Text.of("(no series or table has these words; for other sources type maplestats search)",
                        "(aucune série ni aucun tableau ne contient ces mots ; pour d'autres sources, tapez maplestats search)"));
            }
            List<String> once = new ArrayList<>(new LinkedHashSet<>(tables));
            result("ms_tables", String.join(" ", once));
            result("ms_series", String.join(" ", series));
            Macro.setLocal("ms_n", String.valueOf(once.size() + series.size()));
        });
    }

    /** A search's results; none when that source refuses the words or is down. */
    private static List<Object> listed(String tool, String field, Map<String, Object> arguments) {
        try {
            return Json.array(Json.object(client().run(tool, arguments)).get(field));
        } catch (MapleStatsException error) {
            if (error.rc != MapleStatsException.TOOL) {
                throw error;
            }
            paragraph(0, "(" + plain(tool + ": " + error.getMessage()) + ")");
            return new ArrayList<>();
        }
    }

    private static void heading(boolean empty, String text) {
        if (!empty) {
            SFIToolkit.displayln("");
            paragraph(0, "{bf:" + text + "}");
        }
    }

    /** " lang(fr)" for a command this one suggests, unless the setting MAPLESTATS_LANG already says so. */
    private static String asked(String before) {
        return Text.french && !setting("MAPLESTATS_LANG", "en").equalsIgnoreCase("fr") ? before + " lang(fr)" : "";
    }

    private static String tableLink(String table) {
        return "{stata maplestats table " + table + asked(",") + ":" + table + "}";
    }

    // The series the last maplestats table chose, for the rows of a dataset with one per period.
    private static final Map<String, Map<String, Object>> CHOSEN = new LinkedHashMap<>();
    private static final Map<String, String> CHOSEN_LABELS = new LinkedHashMap<>();
    private static String sharedName = "";
    private static final int MOST_SERIES = 300;

    // The largest number Stata can give a value label.
    private static final long MOST_LABELLED = 2147483620L;
    private static final Pattern VECTOR = Pattern.compile(" (Vector|Vecteur) v\\d+\\.");
    private static final long PAGE = 2000;
    private static final int COORDINATES = 100;
    private static final Pattern TRIMMED = Pattern.compile("^(Trimmed to fit|Réponse réduite)|\\s(Trimmed to fit|Réponse réduite)");

    // The Bank's tool says it left out dates in a sentence of its own, before or without the one above.
    private static final Pattern BANK_CUT = Pattern.compile("Returned the most recent [0-9,]+ of [0-9,]+ observation dates;[^.]*\\."
            + "|Seules les [^.]* dates d'observation [^.]*\\.|(Trimmed to fit|Réponse réduite).*");

    // The server's reasons when Statistics Canada's service is down, not when a series does not exist.
    private static final Pattern OUTAGE = Pattern.compile("WDS is unavailable|the fallback answers at most"
            + "|SDW est indisponible|la réponse de remplacement compte");

    private static boolean outage(Object refused) {
        return OUTAGE.matcher(Json.text(Json.object(refused).get("reason"))).find();
    }

    /** The result of a call that has no options of its own, from the folder in cache() when it has it. */
    private static Object cached(String tool, Map<String, Object> arguments) throws IOException {
        Map<String, String> options = new LinkedHashMap<>();
        arguments.forEach((name, value) -> options.put(name, value instanceof List ? Json.write(value) : Json.text(value)));
        Cache cache = cache(tool, options);
        Map<String, Object> saved = cache == null || !local("ms_cache_replace").isEmpty() ? null : cache.read();
        if (saved != null) {
            return saved.get("payload");
        }
        Object answer = client().run(tool, arguments);

        // Kept, an answer cut by an outage would hide the series from every later run.
        if (cache != null && Json.array(Json.object(answer).get("failed")).stream().noneMatch(StataMain::outage)) {
            cache.write(arguments, Json.write(answer));
        }
        return answer;
    }

    private static Map<String, Object> metadata(String number, Table.Dimension dimension) throws IOException {
        Map<String, Object> arguments = new LinkedHashMap<>();
        arguments.put("product_id", number);
        arguments.put("member_limit", PAGE);
        arguments.put("footnote_limit", 1L);
        if (dimension != null) {
            arguments.put("dimension", (long) dimension.position);
            arguments.put("member_offset", (long) dimension.members.size());
        }
        try {
            return Json.object(cached("wds_get_cube_metadata", arguments));
        } catch (MapleStatsException error) {
            if (!error.code.equals(Words.NOT_FOUND) || dimension != null) {
                throw error;
            }
            throw new MapleStatsException(error.rc, Text.of(
                    "Statistics Canada has no table " + number + ". To look for one by its subject, type maplestats find and"
                            + " words of it.",
                    "Statistique Canada n'a pas de tableau " + number + ". Pour en chercher un par son sujet, tapez maplestats"
                            + " find et des mots de ce sujet."), error.code);
        }
    }

    /** The rest of a dimension's members, when the first page did not hold them all. */
    private static void complete(Table table, Table.Dimension dimension) throws IOException {
        while (dimension.members.size() < dimension.count) {
            int before = dimension.members.size();
            for (Object item : Json.array(metadata(table.number, dimension).get("dimensions"))) {
                dimension.add(Json.object(item));
            }
            if (dimension.members.size() == before) {
                return;
            }
        }
    }

    /** Shows a table's dimensions, or turns the members typed into vectors. */
    public static int table(String[] args) {
        return guarded(() -> {
            String typed = Options.unquote(local("table"));
            Matcher early = Pattern.compile("^([0-9-]{8,})\\s+([a-zA-Z].*)$").matcher(typed);
            if (early.find()) {
                throw new MapleStatsException(MapleStatsException.SYNTAX, Text.of(
                        "options go after a comma: maplestats table " + early.group(1) + ", " + early.group(2),
                        "les options viennent après une virgule : maplestats table " + early.group(1) + ", " + early.group(2)));
            }
            String number = typed.matches("[0-9 -]+") ? Table.number(typed) : typed;
            if (!number.matches("[0-9-]{13}")) {
                throw new MapleStatsException(MapleStatsException.SYNTAX, Text.of(
                        number + " is not a table number such as 14-10-0287; to look for one, type maplestats find",
                        number + " n'est pas un numéro de tableau comme 14-10-0287 ; pour en trouver un, tapez maplestats find"));
            }
            Table table = new Table(metadata(number, null));
            if (!table.number.matches("[0-9-]{13}")) {
                throw new MapleStatsException(MapleStatsException.TOOL, Text.of(
                        "the server did not return a table number", "le serveur n'a pas renvoyé un numéro de tableau"));
            }
            result("ms_table_number", table.number);
            result("ms_table_title", table.title);
            List<String> options = new ArrayList<>();
            table.dimensions.forEach(dimension -> options.add(dimension.option));
            result("ms_dimensions", String.join(" ", options));
            if (!local("members").isEmpty()) {
                members(table, local("members"));
            } else if (!local("ms_show").isEmpty()) {
                show(table);
            } else {
                choose(table);
            }
        });
    }

    private static void show(Table table) {
        SFIToolkit.displayln("");
        paragraph(0, "{bf:" + plain(table.number) + "}  " + plain(table.title) + " (" + plain(table.span) + ")");
        for (Table.Dimension dimension : table.dimensions) {
            SFIToolkit.displayln("");
            paragraph(4, "{bf:" + plain(dimension.option) + "()}  " + plain(dimension.name) + ", "
                    + dimension.count + Text.of(dimension.count == 1 ? " member" : " members", dimension.count == 1 ? " membre" : " membres")
                    + (total(table, dimension) == null ? Text.of(" (type one)", " (à taper)")
                            : Text.of(" (if left out: ", " (par défaut : ") + plain(total(table, dimension).name) + ")"));
            list(table, dimension, dimension.members, 10);
        }
        SFIToolkit.displayln("");
        boolean click = local("ms_changed").equals("0");
        paragraph(0, Text.of("Load some series:", "Charger des séries :"));
        command(example(table, Map.of()) + " last(24)" + asked("") + " clear", click);
        paragraph(0, Text.of("Load the whole table:", "Charger le tableau entier :"));
        command("maplestats table " + table.number + "," + asked("") + " clear", click);
    }

    /** A command on a line of its own; a click runs it, unless that would drop unsaved data. */
    private static void command(String text, boolean click) {
        paragraph(4, click ? "{stata `\"" + text + "\"':" + plain(text) + "}" : "{cmd:" + plain(text) + "}");
    }

    /** The member a dimension gets when none is typed, or null when it has no total. */
    private static Table.Member total(Table table, Table.Dimension dimension) {
        try {
            return table.usual(dimension);
        } catch (MapleStatsException needed) {
            return null;
        }
    }

    /** A command that works: what was typed, and the first member of the dimensions that need one. */
    private static String example(Table table, Map<Table.Dimension, String> typed) {
        Map<Table.Dimension, String> members = new LinkedHashMap<>();
        for (Table.Dimension dimension : table.dimensions) {
            if (typed.containsKey(dimension)) {
                members.put(dimension, typed.get(dimension));
            } else if (dimension == table.dimensions.get(0) || total(table, dimension) == null) {
                members.put(dimension, dimension.members.get(0).name);
            }
        }
        return "maplestats table " + table.number + "," + options(members);
    }

    private static String options(Map<Table.Dimension, String> members) {
        StringBuilder out = new StringBuilder();
        members.forEach((dimension, member) -> out.append(" ").append(dimension.option).append("(").append(member).append(")"));
        return out.toString();
    }

    /** The commands that an error about the members of a table ends with. */
    private static void ways(Table table, Map<Table.Dimension, String> typed, boolean some) {
        String how = List.of("append", "merge", "merge2", "frame").stream().map(StataMain::local)
                .filter(option -> !option.isEmpty()).findFirst().orElse("clear");
        String periods = List.of("last", "from", "to", "date", "year", "month", "qtr").stream().map(StataMain::local)
                .filter(option -> !option.isEmpty()).map(option -> " " + option).collect(Collectors.joining());
        String apart = !local("frame").isEmpty() || how.equals("clear") ? how : "frame(whole)";
        after = () -> {
            if (some) {
                paragraph(0, Text.of("Load some series:", "Charger des séries :"));
                command(example(table, typed) + periods + asked("") + " " + how, true);
            }
            paragraph(0, typed.isEmpty() ? Text.of("Load the whole table:", "Charger le tableau entier :")
                    : Text.of("Load every series of what you typed, from the file of the whole table:",
                            "Charger toutes les séries de ce que vous avez tapé, du fichier du tableau entier :"));
            command("maplestats download " + table.number + "," + options(typed) + periods + asked("") + " " + apart, true);
        };
    }

    /** Every dimension without a total that was left out, with its first members. */
    private static MapleStatsException needed(Table table, List<Table.Dimension> lacking, Map<Table.Dimension, String> typed,
            List<List<Table.Member>> chosen) {
        long size = 1;
        for (List<Table.Member> members : chosen) {
            size *= members.size();
        }
        StringBuilder out = new StringBuilder(Text.of("type a member for each of these dimensions, which have no total:",
                "tapez un membre pour chacune de ces dimensions, qui n'ont pas de total :"));
        for (Table.Dimension dimension : lacking) {
            out.append("\n").append(dimension.option).append("()  ").append(dimension.name);
            for (Table.Member member : dimension.members.subList(0, Math.min(5, dimension.members.size()))) {
                out.append("\n  ").append(member.id).append("  ").append(member.name);
            }
            if (dimension.count > 5) {
                out.append(Text.of("\n  and ", "\n  et ")).append(dimension.count - 5)
                        .append(Text.of(" more: see members(", " de plus : voir members(")).append(dimension.option).append(")");
            }
            if (size * dimension.count <= MOST_SERIES) {
                out.append(Text.of("\n  or _all for every one", "\n  ou _all pour tous"));
            }
        }
        ways(table, typed, true);
        return new MapleStatsException(MapleStatsException.SYNTAX, out.toString());
    }

    private static void list(Table table, Table.Dimension dimension, List<Table.Member> members, int most) {
        for (Table.Member member : members.subList(0, Math.min(most, members.size()))) {
            paragraph(8, member.id + "  " + plain(member.name));
        }
        long more = (members == dimension.members ? dimension.count : members.size()) - most;
        if (more > 0) {
            paragraph(8, "{stata maplestats table " + table.number + ", members(" + dimension.option + ")" + asked("") + ":"
                    + more + Text.of(" more", " de plus") + "}");
        }
    }

    /** All of a dimension's members, or those with the words typed after its name. */
    private static void members(Table table, String typed) throws IOException {
        String[] parts = Options.unquote(typed).split("\\s+", 2);
        Table.Dimension dimension = table.dimension(parts[0]);
        complete(table, dimension);
        List<Table.Member> found = new ArrayList<>(dimension.members);
        if (parts.length > 1) {
            found.removeIf(member -> !Table.contains(member, Options.unquote(parts[1])));
        }
        SFIToolkit.displayln("");
        paragraph(4, "{bf:" + plain(dimension.option) + "()}  " + plain(dimension.name) + ", " + found.size()
                + Text.of(" of ", " sur ") + dimension.count);
        list(table, dimension, found, Integer.MAX_VALUE);
        Macro.setLocal("ms_n", String.valueOf(found.size()));
    }

    private static void choose(Table table) throws IOException {
        Map<Table.Dimension, String> typed = new LinkedHashMap<>();
        for (Map.Entry<String, String> option : Options.parse(local("options")).entrySet()) {
            Table.Dimension dimension = table.dimension(option.getKey());
            if (typed.put(dimension, Json.text(option.getValue())) != null) {
                throw new MapleStatsException(MapleStatsException.SYNTAX, "option " + dimension.option
                        + Text.of("() given twice", "() indiquée deux fois"));
            }
        }
        List<List<Table.Member>> chosen = new ArrayList<>();
        List<Integer> named = new ArrayList<>();
        List<String> assumed = new ArrayList<>();
        List<Table.Dimension> lacking = new ArrayList<>();
        for (Table.Dimension dimension : table.dimensions) {
            if (typed.containsKey(dimension)) {
                complete(table, dimension);
                named.add(chosen.size());
                chosen.add(table.pick(dimension, typed.get(dimension)));
            } else {
                Table.Member usual = total(table, dimension);
                if (usual == null) {
                    lacking.add(dimension);
                    continue;
                }
                chosen.add(List.of(usual));
                if (dimension.count > 1) {
                    assumed.add(dimension.option + "(" + usual.name + ")");
                }
            }
        }
        if (!lacking.isEmpty()) {
            throw needed(table, lacking, typed, chosen);
        }
        ways(table, typed, false);
        List<List<Table.Member>> series = Table.combinations(chosen, MOST_SERIES);
        after = null;
        List<Object> coordinates = new ArrayList<>();
        series.forEach(members -> coordinates.add(Table.coordinate(members)));

        // One series comes back as the answer itself; several come in a list.
        List<Object> found = new ArrayList<>();
        Map<String, String> outages = new LinkedHashMap<>();
        for (int start = 0; start < coordinates.size(); start += COORDINATES) {
            Map<String, Object> arguments = new LinkedHashMap<>();
            arguments.put("product_id", table.number);
            arguments.put("coordinates",
                    new ArrayList<>(coordinates.subList(start, Math.min(start + COORDINATES, coordinates.size()))));
            arguments.put("latest_n", 1L);
            Map<String, Object> answer = Json.object(cached("wds_get_data_from_cube_coord", arguments));
            List<Object> several = answer.get("series") instanceof List ? Json.array(answer.get("series")) : List.of();
            found.addAll(several.isEmpty() ? List.of(answer) : several);
            Json.array(answer.get("failed")).stream().filter(StataMain::outage).map(Json::object).forEach(refused ->
                    outages.put(unpadded(refused.get("coordinate")), Json.text(refused.get("reason"))));
        }
        Map<String, String> vectors = new LinkedHashMap<>();
        for (Object item : found) {
            Map<String, Object> one = Json.object(item);
            String vector = Json.text(one.get("vector_id"));
            if (!vector.isEmpty() && !vector.equals("0")) {
                vectors.put(unpadded(one.get("coordinate")), vector);
            }
        }

        List<Integer> varying = Table.varying(chosen);
        List<String> names = Table.names(series, varying, named);
        List<String> given = Options.words(local("names"));
        boolean rows = !local("rows").equals("0");
        if (rows && !given.isEmpty() && given.size() != 1) {
            throw new MapleStatsException(MapleStatsException.SYNTAX, Text.of(
                    "option names(): with one row per series and period, type one name, for the values",
                    "option names() : avec une ligne par série et période, tapez un seul nom, celui des valeurs"));
        }
        if (!rows && !given.isEmpty() && given.size() != series.size()) {
            throw new MapleStatsException(MapleStatsException.SYNTAX, Text.of(
                    "option names(): " + given.size() + " names for " + series.size() + " series",
                    "option names() : " + given.size() + " noms pour " + series.size() + " séries"));
        }
        List<Integer> keyed = keys(table, series.get(0), varying, named, rows);
        CHOSEN.clear();
        CHOSEN_LABELS.clear();
        keyed.forEach(i -> CHOSEN_LABELS.put(table.dimensions.get(i).option, table.dimensions.get(i).name));
        List<String> ids = new ArrayList<>();
        List<String> pairs = new ArrayList<>();
        List<String> missing = new ArrayList<>();
        for (int i = 0; i < series.size(); i++) {
            String vector = vectors.get(Json.text(coordinates.get(i)));
            if (vector == null || !vector.matches("[0-9]+")) {
                List<String> members = new ArrayList<>();
                series.get(i).forEach(member -> members.add(member.name));
                String reason = outages.get(Json.text(coordinates.get(i)));
                missing.add(reason == null
                        ? Text.of("The table has no series for: ", "Le tableau n'a pas de série pour : ") + String.join("; ", members)
                        : Text.of("Not returned: ", "Série non obtenue : ") + String.join("; ", members) + ": " + reason);
                continue;
            }
            ids.add("v" + vector);
            pairs.add((given.isEmpty() || rows ? names.get(i) : given.get(i)) + "=v" + vector);
            CHOSEN.put(vector, table.describe(series.get(i), keyed));
        }
        if (ids.isEmpty()) {
            throw new MapleStatsException(MapleStatsException.TOOL, Text.of("table ", "tableau ") + table.number + ": "
                    + String.join(" | ", missing.subList(0, Math.min(3, missing.size()))));
        }
        if (!assumed.isEmpty()) {
            paragraph(0, "(" + Text.of("not typed, so: ", "non précisé, donc : ") + plain(String.join(" ", assumed)) + ")");
        }
        for (String members : missing.subList(0, Math.min(5, missing.size()))) {
            paragraph(0, "{err:" + plain(members) + "}");
        }
        if (missing.size() > 5) {
            paragraph(0, "{err:(" + (missing.size() - 5) + Text.of(" more)", " de plus)") + "}");
        }
        List<String> keys = new ArrayList<>();
        keyed.forEach(i -> keys.add(table.dimensions.get(i).option));
        result("ms_varying", String.join(" ", keys));
        int shared = Table.shared(keyed, named);
        sharedName = shared < 0 ? "" : series.get(0).get(shared).name;
        result("ms_shared", !given.isEmpty() ? given.get(0) : shared < 0 ? ""
                : Table.names(series.subList(0, 1), List.of(shared), named).get(0));
        result("ms_place", series.get(0).get(0).name);
        result("ms_vectors", String.join(" ", ids));
        result("ms_pairs", String.join(" ", pairs));
        Macro.setLocal("ms_n_missing", String.valueOf(missing.size()));
    }

    /** A coordinate as it is asked for, without the zeros the server adds up to ten places. */
    private static String unpadded(Object coordinate) {
        return Json.text(coordinate).replaceAll("(\\.0)+$", "");
    }

    /**
     * The dimensions that tell the rows apart. With merge, also one typed with a single member
     * when the data in memory have it among others: Alberta's values are not Ontario's. With
     * append, also those the data in memory hold.
     */
    /** The text variable in memory that has this member among others, under a name that is not a dimension's. */
    private static String holder(Table table, String member) {
        for (int variable = 1; variable <= Data.getVarCount(); variable++) {
            String name = Data.getVarName(variable);
            if (!Data.isVarTypeStr(variable) || table.dimensions.stream().anyMatch(d -> d.option.equals(name))) {
                continue;
            }
            boolean held = false;
            boolean others = false;
            for (long row = 1; row <= Data.getObsTotal(); row++) {
                boolean same = member.equals(Data.getStr(variable, row));
                held |= same;
                others |= !same;
                if (held && others) {
                    return name;
                }
            }
        }
        return null;
    }

    private static List<Integer> keys(Table table, List<Table.Member> first, List<Integer> varying,
            List<Integer> named, boolean rows) {
        List<Integer> out = new ArrayList<>(varying);
        if (!local("append").isEmpty() && rows) {

            // A panel in memory names its places: the new rows name theirs, even when there is one.
            for (int i = 0; i < table.dimensions.size(); i++) {
                int variable = Data.getVarIndex(table.dimensions.get(i).option);
                if (!out.contains(i) && variable > 0 && Data.isVarTypeStr(variable)) {
                    out.add(i);
                }
            }
            out.sort(null);
        }
        if (local("merge").isEmpty()) {
            return out;
        }
        for (int i : named) {
            String option = table.dimensions.get(i).option;
            int variable = varying.contains(i) ? 0 : Data.getVarIndex(option);
            String member = first.get(i).name;
            if (variable < 1) {
                String renamed = !varying.contains(i) ? holder(table, member) : null;
                if (renamed != null && !rows) {
                    paragraph(0, "{err:(" + Text.of("every row gets the values of " + plain(member) + ", and " + renamed
                                    + " in memory has other names too; to match on it, type rename " + renamed + " " + option
                                    + " and add long",
                            "chaque ligne reçoit les valeurs de " + plain(member) + ", et " + renamed
                                    + " en mémoire contient aussi d'autres noms ; pour apparier selon elle, tapez rename "
                                    + renamed + " " + option + " et ajoutez long") + ")}");
                } else if (renamed != null) {
                    throw new MapleStatsException(111, Text.of("option merge: " + renamed + " in memory has " + member
                                    + ", but long matches on a variable called " + option + ": rename " + renamed + " " + option
                                    + ", or leave out long to give every row the same values",
                            "option merge : " + renamed + " en mémoire contient " + member
                                    + ", mais long apparie selon une variable appelée " + option + " : tapez rename " + renamed + " "
                                    + option + ", ou retirez long pour donner les mêmes valeurs à toutes les lignes"));
                }
                if (rows && i == 0 && !varying.contains(i)) {
                    paragraph(0, "(" + Text.of("no variable " + option + " in memory, so every row gets the values of ",
                            "aucune variable " + option + " en mémoire : chaque ligne reçoit les valeurs de ") + plain(member) + ")");
                }
                continue;
            }
            if (!Data.isVarTypeStr(variable)) {

                // A number with value labels, as encode makes: its places cannot be compared here.
                if (rows) {
                    throw new MapleStatsException(111, Text.of("option merge: with long, the data in memory need a text variable "
                                    + option + " with the names the table uses; rename yours, or make it with decode",
                            "option merge : avec long, les données en mémoire doivent avoir une variable texte "
                                    + option + " avec les noms du tableau ; renommez la vôtre, ou créez-la avec decode"));
                }
                paragraph(0, "{err:(" + Text.of("every " + option + " in memory gets the values of ",
                        "chaque " + option + " en mémoire reçoit les valeurs de ") + plain(member) + ")}");
                continue;
            }
            boolean held = false;
            boolean others = false;
            for (long row = 1; row <= Data.getObsTotal() && !(held && others); row++) {
                boolean same = member.equals(Data.getStr(variable, row));
                held |= same;
                others |= !same;
            }
            if (held && rows) {
                out.add(i);
            } else if (others) {
                String every = Text.of("every " + option + " in memory gets the values of ",
                        "chaque " + option + " en mémoire reçoit les valeurs de ") + plain(member);
                paragraph(0, held ? "{err:(" + every + Text.of("; add long to match on " + option,
                        "; ajoutez long pour apparier selon " + option) + ")}" : "(" + every + ")");
            }
        }
        out.sort(null);
        return out;
    }

    /** One row per period loses which member each series is: puts it back as variables. */
    private static void addMembers(Shape shape) {
        if (local("ms_table").isEmpty() || CHOSEN_LABELS.isEmpty()) {
            return;
        }
        List<Map<String, Object>> rows = new ArrayList<>();
        for (Map<String, Object> row : shape.rows) {
            Map<String, Object> members = CHOSEN.get(Json.text(row.get("vector_id")));
            if (members == null) {
                return;
            }
            Map<String, Object> full = new LinkedHashMap<>(members);
            row.forEach(full::putIfAbsent);
            rows.add(full);
        }
        shape.rows = rows;
        shape.labels.putAll(CHOSEN_LABELS);
        if (!local("ms_value").isEmpty() && !sharedName.isEmpty()) {
            String unit = shape.labels.getOrDefault("value", "").replaceFirst("^\\S+ ?\\(?", "").replaceFirst("\\)$", "");
            shape.labels.put("value", Shape.label(sharedName, unit));
        }
    }

    // The frequency codes of Statistics Canada's tables that say how long a period is.
    private static final Map<Long, String> FREQUENCIES = Map.ofEntries(Map.entry(1L, "daily"), Map.entry(2L, "weekly"),
            Map.entry(4L, "biweekly"), Map.entry(6L, "monthly"), Map.entry(7L, "bimonthly"), Map.entry(9L, "quarterly"),
            Map.entry(11L, "semi-annual"), Map.entry(12L, "annual"), Map.entry(13L, "annual"), Map.entry(14L, "annual"),
            Map.entry(15L, "annual"), Map.entry(16L, "annual"), Map.entry(17L, "annual"),
            Map.entry(19L, "occasional quarterly"), Map.entry(20L, "occasional monthly"));

    /** A variable of the table's file: what it is called, and which column of the file fills it. */
    private static final class Kept {
        final String name;
        final String label;
        final int column;
        final boolean numeric;
        int width = 1;
        int index;

        Kept(String name, String label, int column, boolean numeric) {
            this.name = name;
            this.label = label;
            this.column = column;
            this.numeric = numeric;
        }
    }

    /**
     * The full table as Statistics Canada publishes it, kept in a folder and read twice: once to
     * count the rows that are wanted, once to put them in Stata. Rows left out are never held.
     */
    public static int download(String[] args) {
        return guarded(() -> {
            String typed = Options.unquote(local("what"));
            String number = typed.matches("[0-9 -]+") ? Table.number(typed) : typed;
            if (!number.matches("[0-9-]{13}")) {
                throw new MapleStatsException(MapleStatsException.SYNTAX, Text.of(
                        typed + " is not a table number such as 14-10-0287; to look for one, type maplestats find",
                        typed + " n'est pas un numéro de tableau comme 14-10-0287 ; pour en trouver un, tapez maplestats find"));
            }
            String product = number.replaceAll("[^0-9]", "").substring(0, 8);
            String edition = Text.french ? "fra" : "eng";
            String folder = local("ms_cache").isEmpty()
                    ? setting("MAPLESTATS_CACHE", local("ms_default")) : local("ms_cache");

            // The table's metadata is kept beside its file.
            Macro.setLocal("ms_cache", inert(folder));
            Table table = new Table(metadata(number, null));
            long frequency = frequencyCode(metadata(number, null));

            String given = local("using");
            Path zip;
            boolean fresh = false;
            if (!given.isEmpty()) {
                zip = resolve(Options.unquote(given));
                if (!Files.isRegularFile(zip)) {
                    throw new MapleStatsException(601, Text.of("file not found: ", "fichier introuvable : ") + zip);
                }
                byte[] start;
                try (InputStream in = Files.newInputStream(zip)) {
                    start = in.readNBytes(2);
                }
                if (start.length < 2 || start[0] != 'P' || start[1] != 'K') {
                    throw new MapleStatsException(MapleStatsException.TOOL, Text.of(
                            zip + " is not a zip file; a web page saved under that name is the usual cause",
                            zip + " n'est pas un fichier zip ; la cause habituelle est une page web enregistrée sous ce nom"));
                }
            } else {
                zip = resolve(folder).resolve("statcan_" + product + "-" + edition + ".zip");
                if (!Files.isRegularFile(zip) || !local("ms_cache_replace").isEmpty()) {
                    String address = "https://www150.statcan.gc.ca/n1/tbl/csv/" + product + "-" + edition + ".zip";
                    long size = client().size(address);
                    paragraph(0, Text.of("(downloading ", "(téléchargement de ") + address
                            + (size < 0 ? "" : ", " + megabytes(size)) + " ...)");

                    // A refusal of the file also gives the command that does without it.
                    after = () -> {
                        paragraph(0, Text.of("Some series load without that file:", "Des séries se chargent sans ce fichier :"));
                        command(example(table, Map.of()) + asked("") + " "
                                + (local("frame").isEmpty() ? "clear" : "frame(" + local("frame") + ")"), true);
                    };
                    client().download(address, zip);
                    after = null;
                    fresh = true;
                }
            }
            loadTable(table, product, zip, frequency, fresh);
        });
    }

    private static long frequencyCode(Map<String, Object> metadata) {
        Object code = metadata.get("frequency_code");
        return code instanceof Long ? (Long) code : 0;
    }

    /** year(), month() and qtr() in the notes, and for maplestats code, whose script has the whole range. */
    private static void noteKept() {
        String typed = new Periods(local("ms_keep")).typed;
        if (!typed.isEmpty()) {
            addNote(Text.of("Periods kept: ", "Périodes gardées : ") + typed);
            Characteristic.setDtaChar("maplestats_kept", typed);
        }
    }

    private static void loadTable(Table table, String product, Path zip, long frequency, boolean fresh)
            throws IOException {

        // The members typed for each dimension; a dimension not typed keeps every member.
        List<Set<String>> wanted = new ArrayList<>();
        table.dimensions.forEach(dimension -> wanted.add(null));
        Map<String, Object> members = new LinkedHashMap<>();
        for (Map.Entry<String, String> option : Options.parse(local("options")).entrySet()) {
            Table.Dimension dimension = table.dimension(option.getKey());
            complete(table, dimension);
            List<Table.Member> picked = table.pick(dimension, Json.text(option.getValue()));
            Set<String> ids = new LinkedHashSet<>();
            List<Object> names = new ArrayList<>();
            picked.forEach(member -> {
                ids.add(String.valueOf(member.id));
                names.add(member.name);
            });
            if (wanted.set(table.dimensions.indexOf(dimension), ids) != null) {
                throw new MapleStatsException(MapleStatsException.SYNTAX, "option " + dimension.option
                        + Text.of("() given twice", "() indiquée deux fois"));
            }
            members.put(dimension.name, names);
        }
        String from = local("from");
        String to = local("to");
        Periods typed = new Periods(local("ms_keep"));
        int latest = local("last").isEmpty() ? 0 : Integer.parseInt(local("last"));
        List<String> keep = Options.words(local("keep"));

        List<Kept> columns = new ArrayList<>();
        TreeMap<String, Long> periods = new TreeMap<>();
        Set<String> units = new LinkedHashSet<>();
        Set<String> every = new HashSet<>();
        Map<String, String[]> problems = new HashMap<>();
        String[] problem = {"", ""};
        Map<String, Boolean> coordinates = new HashMap<>();
        Download.read(zip, product, (layout, rows) -> {
            columns.addAll(columns(table, layout, !local("allvars").isEmpty() || !keep.isEmpty(), keep));
            List<String> row;
            for (long read = 1; (row = rows.next()) != null; read++) {
                stopped(read);
                if (row.size() < layout.header.size()) {
                    continue;
                }
                every.add(row.get(layout.date));
                if (!wanted(layout, row, wanted, coordinates, from, to, typed)) {
                    continue;
                }
                periods.merge(row.get(layout.date), 1L, Long::sum);
                List<String> line = row;
                String[] own = problems.computeIfAbsent(row.get(layout.uom) + '\n' + row.get(layout.coordinate), key -> {
                    String members2 = layout.dimensions.stream().map(line::get).collect(Collectors.joining("; "));
                    return new String[] {Basis.problem(line.get(layout.uom), members2, table.title), line.get(layout.uom)};
                });
                if (problem[0].isEmpty()) {
                    problem[0] = own[0];
                    problem[1] = own[1];
                }
                if (units.size() < 2) {
                    String scale = layout.scale < 0 ? "" : row.get(layout.scale).trim();
                    units.add(row.get(layout.uom) + (scale.isEmpty() || scale.startsWith("unit") ? "" : ", " + scale));
                }
                for (Kept column : columns) {
                    if (!column.numeric && column.column > 0) {
                        String text = row.get(column.column);

                        // A character takes at most three bytes, so most need no counting.
                        if (text.length() * 3 > column.width) {
                            column.width = Math.max(column.width, text.getBytes(StandardCharsets.UTF_8).length);
                        }
                    }
                }
            }
        });

        // A code such as "occasional" (quarterly population) says nothing: all the file's periods do.
        String step = FREQUENCIES.get(frequency);
        if (step == null) {
            step = Shape.steps(every.stream().map(Download::day).collect(Collectors.toList()));
        }
        typed.check(step == null ? "" : step);
        while (latest > 0 && periods.size() > latest) {
            periods.pollFirstEntry();
        }
        long total = periods.values().stream().mapToLong(Long::longValue).sum();
        if (total == 0 && !typed.typed.isEmpty()) {
            throw Periods.none(typed.typed);
        }
        if (total == 0) {
            throw new MapleStatsException(2000, Text.of(
                    "no rows of table " + table.number + " match these options; the table runs from ",
                    "aucune ligne du tableau " + table.number + " ne correspond à ces options ; le tableau va de ")
                    + table.span);
        }

        // Each period as a Stata date, worked out once.
        List<Object> texts = new ArrayList<>(periods.keySet());
        Dates dates = Dates.of("ref_date", texts, step == null ? "" : step);
        Map<String, Double> dated = new HashMap<>();
        if (dates != null) {
            for (int i = 0; i < texts.size(); i++) {
                dated.put((String) texts.get(i), (Double) dates.values.get(i));
            }
        }

        failOn(Data.setObsTotal(total), Text.of(
                "not enough memory for " + total + " observations: choose fewer members or periods, or keep()",
                "mémoire insuffisante pour " + total + " observations : choisissez moins de membres ou de périodes, ou keep()"));
        String unit = units.size() == 1 ? units.iterator().next() : "";
        int months = Basis.months(step == null ? "" : step);
        for (Kept column : columns) {
            boolean date = column.column == 0;
            boolean strL = column.width > MAX_STR;
            if (date && dates == null) {
                column.width = periods.keySet().stream().mapToInt(String::length).max().orElse(1);
            }
            failOn(column.numeric && !(date && dates == null) ? Data.addVarDouble(column.name)
                    : strL ? Data.addVarStrL(column.name) : Data.addVarStr(column.name, column.width),
                    Text.of("could not add the variable ", "impossible d'ajouter la variable ") + column.name);
            column.index = Data.getVarIndex(column.name);
            Data.setVarLabel(column.index, inert(Shape.label(column.label, column.name.equals("value") ? unit : "")));
            if (column.numeric) {
                Data.setVarFormat(column.index, date && dates != null ? dates.format : "%12.0g");
            } else if (column.width > MAX_DISPLAY) {
                Data.setVarFormat(column.index, "%" + MAX_DISPLAY + "s");
            }
        }

        long[] flagged = {0};
        Download.read(zip, product, (layout, rows) -> {
            long at = 0;
            List<String> row;
            for (long read = 1; (row = rows.next()) != null; read++) {
                stopped(read);
                if (row.size() < layout.header.size() || !wanted(layout, row, wanted, coordinates, from, to, typed)
                        || !periods.containsKey(row.get(layout.date))) {
                    continue;
                }
                at++;
                if (layout.status >= 0 && !row.get(layout.status).isEmpty()) {
                    flagged[0]++;
                }
                for (Kept column : columns) {
                    String text = row.get(column.column);
                    int rc;
                    if (column.column == 0 && dates != null) {
                        rc = Data.storeNum(column.index, at, dated.get(text));
                    } else if (column.numeric && column.column != 0) {
                        rc = Data.storeNum(column.index, at, parsed(text));
                    } else {
                        rc = Data.storeStr(column.index, at, inert(text));
                    }
                    failOn(rc, Text.of("could not fill the variable ", "impossible de remplir la variable ") + column.name);
                }
            }
        });
        for (Kept column : columns) {
            if (column.name.equals("value")) {
                Characteristic.setVariableChar("value", "maplestats_basis",
                        inert(Basis.write(months, problem[0], false, true, problem[1])));
            }
        }
        Map<String, String> roles = new LinkedHashMap<>();
        table.dimensions.forEach(dimension -> roles.put(dimension.option, "member"));
        roles.put("unit", "unit");
        bindRows(table.number + local("options") + from + to + latest, roles, "");
        if (columns.stream().anyMatch(column -> column.name.equals("value"))) {
            Characteristic.setVariableChar("value", "maplestats_title", inert(table.title));
        }
        Data.updateModified();
        record(table, members, zip, periods, from, to, latest, columns, total, fresh, flagged[0]);
    }

    /** The source, in the dataset's notes, and what the .ado returns. */
    private static void record(Table table, Map<String, Object> members, Path zip, TreeMap<String, Long> periods,
            String from, String to, int latest, List<Kept> columns, long total, boolean fresh, long flagged)
            throws IOException {
        String pid = table.number.replaceAll("[^0-9]", "");
        String language = Text.french ? "fr" : "en";
        String fetched = Files.getLastModifiedTime(zip).toInstant().toString();
        String citation = Text.of("Statistics Canada. Table ", "Statistique Canada. Tableau ") + table.number + " "
                + table.title + ". https://doi.org/10.25318/" + pid + (Text.french ? "-fra" : "-eng");
        Map<String, Object> arguments = new LinkedHashMap<>();
        arguments.put("product_id", pid.substring(0, 8));
        arguments.put("lang", language);
        if (!members.isEmpty()) {
            arguments.put("members", members);
        }
        if (!from.isEmpty() || latest > 0) {
            arguments.put("start_period", periods.firstKey());
        }
        if (!to.isEmpty()) {
            arguments.put("end_period", periods.lastKey());
        }
        Map<String, Object> provenance = new LinkedHashMap<>();
        provenance.put("source", "statcan-wds");
        provenance.put("url", "https://www150.statcan.gc.ca/t1/tbl1/" + language + "/tv.action?pid=" + pid);
        provenance.put("queried_at", fetched);
        provenance.put("licence", Text.of("Statistics Canada Open Licence", "Licence ouverte de Statistique Canada"));
        String tool = "wds_get_full_table_download";
        List<String> citations = List.of(citation);
        document(tool, arguments, citations, List.of(), List.of(), List.of(), List.of(), List.of(), provenance);
        keepSources(Cite.sources(tool, Map.of("provenance", provenance), citations));
        noteKept();
        Characteristic.setDtaChar("maplestats_shape", "long");

        result("ms_table_number", table.number);
        result("ms_citation", citation);
        result("ms_file", zip.toString());
        result("ms_time", columns.stream().anyMatch(column -> column.column == 0 && column.numeric) ? "date" : "");
        Macro.setLocal("ms_panel", Data.getVarIndex("vector_id") > 0 ? "vector_id" : "");
        Macro.setLocal("ms_n", String.valueOf(total));
        Macro.setLocal("ms_k", String.valueOf(columns.size()));
        SFIToolkit.displayln("(" + counted(total, "observation") + ", " + counted(columns.size(), "variable") + ", "
                + plain(periods.firstKey()) + Text.of(" to ", " à ") + plain(periods.lastKey()) + ")");
        paragraph(0, "(" + Text.of(fresh ? "saved to " : "read from ", fresh ? "enregistré dans " : "lu dans ")
                + plain(zip) + Text.of(", dated ", ", daté du ") + plain(fetched.split("T")[0])
                + (fresh || !local("using").isEmpty() ? "" : Text.of("; add refresh to fetch it again", " ; ajoutez refresh pour le télécharger de nouveau"))
                + ")");
        if (flagged > 0) {
            paragraph(0, "(" + flagged + Text.of(" rows have a flag in status, such as E (use with caution), F (too unreliable),"
                    + " x (confidential) or .. (not available))", " lignes ont un indicateur dans status, comme E (à utiliser avec"
                    + " prudence), F (trop peu fiable), x (confidentiel) ou .. (indisponible))"));
        }
        paragraph(0, plain(citation));
    }

    /** The variables to make: the usual ones, every column with allvars, or those named in keep(). */
    private static List<Kept> columns(Table table, Download.Layout layout, boolean all, List<String> keep) {
        if (layout.dimensions.size() != table.dimensions.size()) {
            throw new MapleStatsException(MapleStatsException.TOOL, Text.of(
                    "the file has " + layout.dimensions.size() + " dimensions and the table " + table.dimensions.size(),
                    "le fichier a " + layout.dimensions.size() + " dimensions et le tableau " + table.dimensions.size()));
        }
        List<Kept> columns = new ArrayList<>();
        columns.add(new Kept("date", Text.of("Reference period", "Période de référence"), layout.date, true));
        for (int i = 0; i < table.dimensions.size(); i++) {
            Table.Dimension dimension = table.dimensions.get(i);
            columns.add(new Kept(dimension.option, dimension.name, layout.dimensions.get(i), false));
        }
        columns.add(new Kept("vector_id", Text.of("Vector", "Vecteur"), layout.vector, true));
        columns.add(new Kept("value", Text.of("Value", "Valeur"), layout.value, true));
        columns.add(new Kept("unit", Text.of("Unit of measure", "Unité de mesure"), layout.uom, false));
        columns.add(new Kept("scale", Text.of("Scalar factor", "Facteur scalaire"), layout.scale, false));
        columns.add(new Kept("status", Text.of("Status", "Statut"), layout.status, false));
        if (all) {
            columns.add(new Kept("symbol", Text.of("Symbol", "Symbole"), layout.symbol, false));
            columns.add(new Kept("dguid", "DGUID", layout.dguid, false));
            columns.add(new Kept("uom_id", Text.of("Unit of measure code", "Code d'unité de mesure"), layout.uomId, true));
            columns.add(new Kept("scalar_id", Text.of("Scalar factor code", "Code de facteur scalaire"), layout.scaleId, true));
            columns.add(new Kept("coordinate", Text.of("Coordinate", "Coordonnées"), layout.coordinate, false));
            columns.add(new Kept("terminated", Text.of("Terminated", "Terminé"), layout.terminated, false));
            columns.add(new Kept("decimals", Text.of("Decimals", "Décimales"), layout.decimals, true));
        }
        columns.removeIf(column -> column.column < 0);
        if (keep.isEmpty()) {
            return columns;
        }
        List<Kept> out = new ArrayList<>();
        for (String name : keep) {
            out.add(columns.stream().filter(column -> column.name.equals(name) && !out.contains(column)).findFirst()
                    .orElseThrow(() -> new MapleStatsException(MapleStatsException.SYNTAX, "keep(): " + name
                            + Text.of(" is not a variable of this table, or is named twice; it has ",
                                    " n'est pas une variable de ce tableau, ou est nommée deux fois ; il a ")
                            + columns.stream().map(column -> column.name).collect(Collectors.joining(" ")))));
        }
        return out;
    }

    private static boolean wanted(Download.Layout layout, List<String> row, List<Set<String>> wanted,
            Map<String, Boolean> coordinates, String from, String to, Periods typed) {
        boolean member = coordinates.computeIfAbsent(row.get(layout.coordinate), coordinate -> {
            String[] ids = coordinate.split("\\.");
            for (int i = 0; i < wanted.size(); i++) {
                if (wanted.get(i) != null && (i >= ids.length || !wanted.get(i).contains(ids[i]))) {
                    return false;
                }
            }
            return true;
        });
        if (!member || from.isEmpty() && to.isEmpty()) {
            return member;
        }
        String day = Download.day(row.get(layout.date));
        return (from.isEmpty() || day.compareTo(from) >= 0) && (to.isEmpty() || day.compareTo(to) <= 0)
                && typed.keeps(day);
    }

    private static double parsed(String text) {
        String number = text.startsWith("v") ? text.substring(1) : text;
        try {
            return number.isEmpty() ? Missing.getValue() : Double.parseDouble(number);
        } catch (NumberFormatException error) {
            return Missing.getValue();
        }
    }

    /** Stops when Break was pressed, which a long file would otherwise ignore. */
    private static void stopped(long read) {
        if (read % 20_000 == 0 && SFIToolkit.pollnow() != 0) {
            throw new MapleStatsException(MapleStatsException.BREAK, "--Break--");
        }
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
            result("ms_options", String.join(" ", Json.object(schema.get("properties")).keySet()));
            result("ms_required", String.join(" ", strings(required)));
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

    /** maplestats vector and boc have options of their own, which the tool's error would not name. */
    private static void shortForms(String tool) {
        if (local("ms_ids").isEmpty()) {
            return;
        }
        Set<String> known = Json.object(Json.object(client().describe(tool).get("inputSchema")).get("properties")).keySet();
        for (String name : Options.parse(local("options")).keySet()) {
            if (!known.contains(name)) {
                throw new MapleStatsException(MapleStatsException.SYNTAX, Text.of("option " + name + "() not allowed; type ",
                        "option " + name + "() non permise ; tapez ")
                        + "last(), from(), to(), date(), year(), month(), qtr(), names(), frequency(), transform(), aggregation(), clear, append, merge, frame()"
                        + Text.of("; see help maplestats", " ; voir help maplestats_fr"));
            }
        }
    }

    public static int get(String[] args) {
        return guarded(() -> {
            String tool = local("tool");
            Cache cache = cache(tool);
            Map<String, Object> saved = cache == null || !local("ms_cache_replace").isEmpty() ? null : cache.read();
            if (saved == null) {
                shortForms(tool);
            }
            Map<String, Object> arguments = saved != null ? Json.object(saved.get("arguments"))
                    : client().arguments(tool, local("options"));
            Object answer = saved != null ? saved.get("payload") : fetch(tool, arguments);
            if (saved == null && !local("all").isEmpty()) {
                answer = everyRow(tool, arguments, answer);
            }
            String keep = cache != null && saved == null ? Json.write(answer) : null;
            Object payload = Tidy.resolveSharedNotes(answer);
            long matched = Tidy.matched(payload);
            int listed = matched == 0 ? 0 : Tidy.listed(payload).size();
            List<String> failed = failed(payload);
            List<String> computed = new Computed(payload).notes;
            if (failed.isEmpty() && Tidy.nothing(payload)) {
                throw Tidy.nothingFound(tool, payload);
            }
            List<String> empty = empty(payload);
            List<String> seriesNotes = Tidy.contextNotes(payload);
            String repeated = Tidy.repeated(payload);
            Tidy.Rows result = Tidy.rows(oneSeries(payload));
            List<String> citations = Cite.named(payload, Tidy.citations(payload)).stream()
                    .map(text -> text.replaceFirst("(T\\d\\d:\\d\\d:\\d\\d)\\.\\d+Z\\)$", "$1Z)")).collect(Collectors.toList());

            Shape shape = new Shape(payload, result.rows, !local("allvars").isEmpty(), !local("wide").isEmpty(),
                    new Periods(local("ms_keep")));
            addMembers(shape);
            Frame frame = new Frame(shape.rows);
            if (local("rawdates").isEmpty()) {
                frame.convertDates(shape.frequency);
            }
            if (frame.rows == 0 || frame.columns.isEmpty()) {
                throw Tidy.nothingFound(tool, payload);
            }
            if (frame.columns.size() > Data.getMaxVars()) {
                throw new MapleStatsException(900, Text.of(
                        "the result has " + frame.columns.size()
                                + " variables, more than maxvar allows; see help set_maxvar",
                        "le résultat a " + frame.columns.size()
                                + " variables, soit plus que maxvar ne le permet; tapez help set_maxvar"));
            }

            // A result with a series missing is not kept, or every later run would miss it too.
            boolean kept = saved != null || failed.isEmpty();
            if (keep != null && kept) {
                cache.write(arguments, keep);
            }

            // Only now, with rows that fit in hand, does the dataset in memory go.
            SFIToolkit.executeCommand("clear", false);
            load(frame, shape);
            labelSeries(frame);
            Map<String, Object> provenance = Tidy.provenance(payload);
            splitLimits(provenance, matched == 0 && (!failed.isEmpty() || Tidy.cut(payload) || Tidy.unread(payload) != null));
            String rowsOf = matched == 0 ? "" : listed + Text.of(" of the ", " des ") + matched
                    + Text.of(" rows that match", " lignes qui correspondent");

            // With long the flags are variables, but merge brings only the values.
            List<String> flags = local("wide").isEmpty() && local("merge").isEmpty() ? List.of() : shape.flags;
            if (shape.basis.containsKey("value") && shape.real != null) {
                bindRows(tool + Json.write(arguments), Map.of("unit", "unit", "vector_id", "vector", "frequency", "frequency"),
                        String.join(" ", shape.real));
                if (Data.getVarIndex("geography") > 0) {
                    Characteristic.setVariableChar("geography", "maplestats_rows",
                            Json.text(Characteristic.getVariableChar("unit", "maplestats_rows")).replaceFirst("\\|.*", "|place"));
                }
            }
            List<String> beside = beside(result.leftOut, payload);
            document(tool, arguments, citations, computed, seriesNotes, flags, empty, failed, provenance);
            beside.forEach(StataMain::addNote);
            noteKept();
            if (local("wide").isEmpty() && !shape.computed.isEmpty() && Data.getVarIndex("value") > 0) {
                Characteristic.setVariableChar("value", "maplestats_computed", inert(shape.computed));
            }
            keepSources(Cite.sources(tool, payload, citations));
            result("ms_found", String.join(" ", frame.named(Options.words(local("ms_ids")))));
            result("ms_time", frame.time());
            result("ms_panel", frame.panel());
            result("ms_dropped", String.join(" ", Tidy.cleanNames(shape.dropped)));
            Macro.setLocal("ms_cache_file", cache == null || !kept ? "" : cache.file.toString());

            Macro.setLocal("ms_n", String.valueOf(frame.rows));
            Macro.setLocal("ms_k", String.valueOf(frame.columns.size()));
            result("ms_citation", String.join("; ", citations.subList(0, Math.min(100, citations.size()))));
            Macro.setLocal("ms_n_citations", String.valueOf(citations.size()));
            result("ms_arguments", Json.write(arguments));
            result("ms_left_out", Json.write(result.leftOut));
            result("ms_licence", Json.text(provenance.get("licence")));
            result("ms_limits", sentences(rowsOf, Json.text(provenance.get("limits"))));
            Macro.setLocal("ms_matched", String.valueOf(matched == 0 ? frame.rows : matched));
            Macro.setLocal("ms_n_failed", String.valueOf(failed.size()));
            Macro.setLocal("ms_n_empty", String.valueOf(empty.size()));
            SFIToolkit.displayln("(" + counted(frame.rows, "observation") + ", " + counted(frame.columns.size(), "variable")
                    + Text.of(" from ", " de ") + plain(tool) + ")");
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
            List<String> brief = briefly(citations);
            brief.subList(0, Math.min(3, brief.size())).forEach(citation -> paragraph(0, plain(citation)));
            if (brief.size() > 3) {
                SFIToolkit.displayln("(" + (brief.size() - 3) + Text.of(" more citations: type {stata notes})", " autres citations : tapez {stata notes})"));
            }
            beside.forEach(line -> paragraph(0, plain(line)));
            if (shape.mixed) {
                paragraph(0, "{err:" + Text.of(
                        "The series have different frequencies, so the time variable counts days."
                                + " Load each frequency by itself, or add frequency(quarterly).",
                        "Les séries n'ont pas la même fréquence : la variable de temps compte des jours."
                                + " Chargez chaque fréquence à part, ou ajoutez frequency(quarterly).") + "}");
            }
            computed.subList(0, Math.min(5, computed.size())).forEach(note -> paragraph(0, plain(note)));
            flags.subList(0, Math.min(5, flags.size())).forEach(
                    flag -> paragraph(0, Text.of("Quality flag, ", "Indicateur de qualité, ") + plain(flag)));
            if (flags.size() > 5) {
                SFIToolkit.displayln("(" + (flags.size() - 5) + Text.of(" more quality flags: type {stata notes})",
                        " autres indicateurs de qualité : tapez {stata notes})"));
            }
            seriesNotes.stream().filter(note -> Shape.TWO_ENDS.matcher(note).find()).limit(3)
                    .forEach(note -> paragraph(0, "{err:" + plain(note) + "}"));
            if (repeated != null) {
                paragraph(0, "{err:" + plain(repeated) + "}");
            }
            if (local("all").isEmpty() && matched == 0 && Tidy.cut(payload)) {
                paragraph(0, "{err:" + Text.of(
                        "The source has more rows than the ones loaded, and does not say how many: add the"
                                + " option all, or narrow the tool's options.",
                        "La source a plus de lignes que celles chargées, sans dire combien : ajoutez l'option"
                                + " all, ou précisez les options de l'outil.")
                        + "}");
            }
            if (Tidy.unread(payload) != null) {
                paragraph(0, "{err:" + plain(Tidy.unread(payload)) + "}");
            }
            if (!local("all").isEmpty() && matched == 0 && !Tidy.complete(payload) && mayHaveMore(tool, arguments, payload)) {
                paragraph(0, "{err:" + Text.of(
                        "This tool does not say how many rows match: there may be more than the ones loaded.",
                        "Cet outil ne dit pas combien de lignes correspondent : il peut y en avoir plus que celles chargées.")
                        + "}");
            }
            empty.subList(0, Math.min(5, empty.size())).forEach(
                    without -> paragraph(0, "{err:" + NO_VALUES.get() + plain(without) + "}"));
            if (empty.size() > 5) {
                paragraph(0, "{err:(" + (empty.size() - 5) + Text.of(" more: type {stata notes})", " de plus : tapez {stata notes})") + "}");
            }
            for (String refused : failed) {
                paragraph(0, "{err:" + Text.of("Not returned: ", "Série non obtenue : ") + plain(refused) + "}");
            }
            if (matched > 0) {
                paragraph(0, "{err:(" + rowsOf + (local("all").isEmpty()
                        ? Text.of(": add the option all to load every row", " : ajoutez l'option all pour toutes les charger")
                        : Text.of(": the tool gives no more in one call; narrow its options, such as the dates",
                                " : l'outil n'en donne pas plus en un appel; précisez ses options, comme les dates")) + ")}");
            }
            if (provenance.get("limits") != null) {
                paragraph(0, "{err:" + Text.of("Limits: ", "Limites : ") + plain(provenance.get("limits")) + "}");
            }
            if (provenance.get("remark") != null) {
                String remark = Json.text(provenance.get("remark"));

                // The web requests behind a CMHC table stay in the notes.
                if (!remark.matches("(?s)(Request|Requête)[ \\u00a0]?: GET .*")) {
                    paragraph(0, Text.of("Note: ", "Note : ") + plain(remark));
                }
            }
            if (!Json.array(provenance.get("caveats")).isEmpty()) {
                SFIToolkit.displayln(Text.of("(cautions on using these data: type {stata notes})",
                        "(mises en garde sur ces données : tapez {stata notes})"));
            }
        });
    }

    /** What a result says of all its rows outside them, such as the unit or an unfinished week. */
    static List<String> beside(Map<String, Object> leftOut, Object payload) {
        List<String> out = new ArrayList<>();
        for (String key : List.of("unit", "year", "frequency", "note", "notes")) {

            // leftOut has only "[list]" for a list.
            Object value = leftOut.containsKey(key) ? Json.object(payload).get(key) : null;
            for (Object item : value instanceof List ? Json.array(value) : Collections.singletonList(value)) {
                if (item instanceof String && !((String) item).isEmpty() || item instanceof Number) {
                    out.add(key + ": " + Json.text(item));
                }
            }
        }
        return out;
    }

    /**
     * Marks the variables that say what each row of value is, so that deflate does not take
     * those of another result after a merge, whoever makes it.
     */
    private static void bindRows(String call, Map<String, String> roles, String real) {
        if (real.length() > MAX_CHAR || Data.getVarIndex("value") < 1
                || roles.keySet().stream().anyMatch(name -> Data.getVarIndex(name) < 1)
                || !Data.isVarTypeStr(Data.getVarIndex("unit"))) {
            return;
        }
        String token = Integer.toHexString(call.hashCode());
        roles.forEach((name, role) -> Characteristic.setVariableChar(name, "maplestats_rows", token + "|" + role));
        long needed = roles.values().stream().filter(role -> !role.equals("frequency")).count();
        Characteristic.setVariableChar("value", "maplestats_rows", token + "|" + needed);
        Characteristic.setVariableChar("value", "maplestats_real", real);
    }

    private static void addNote(String note) {
        int count = Integer.parseInt(Json.text(Characteristic.getDtaChar("note0")));
        Characteristic.setDtaChar("note" + (count + 1), inert(note));
        Characteristic.setDtaChar("note0", String.valueOf(count + 1));
    }

    /**
     * For deflate: the months each value of each variable covers (0: as the date says) and whether
     * its periods have two ends, and a warning on what is known not to be in current dollars. The
     * user decides what to deflate: it stops only when it cannot tell the periods.
     */
    public static int basis(String[] args) {
        return guarded(() -> {
            List<String> spans = new ArrayList<>();
            List<String> twoEnds = new ArrayList<>();
            int touse = Data.getVarIndex(local("touse"));
            int place = 0;
            for (String variable : Options.words(local("varlist"))) {
                String warning = "ms_warning" + ++place;
                boolean named = variable.endsWith("_real");
                String[] known = Json.text(Characteristic.getVariableChar(variable, "maplestats_basis")).split("\\|", 5);
                if (known.length < 5) {
                    spans.add("0");
                    twoEnds.add("0");
                    Macro.setLocal(warning, inert(Basis.warning(variable, named ? "real" : "unit", "", false)));
                    continue;
                }
                int months = Integer.parseInt(known[0]);

                // Each kind of problem, with a unit that has it; "" when some values are money.
                Map<String, String> problems = new LinkedHashMap<>();
                problems.put(known[1], known[4]);

                // A variable of several series: its rows in use say which ones they are, when the
                // variables that say it came with it. After a merge they are those of other values.
                String[] bound = Json.text(Characteristic.getVariableChar(variable, "maplestats_rows")).split("\\|", 2);
                Set<String> places = new LinkedHashSet<>();
                places.add(Json.text(Characteristic.getVariableChar(variable, "maplestats_place")));
                int where = 0;
                Map<String, List<Integer>> roles = new HashMap<>();
                for (int i = 1; bound.length == 2 && i <= Data.getVarCount(); i++) {
                    String[] own = Json.text(Characteristic.getVariableChar(Data.getVarName(i), "maplestats_rows")).split("\\|", 2);
                    if (own.length == 2 && own[0].equals(bound[0]) && !own[1].matches("\\d+")) {
                        roles.computeIfAbsent(own[1], role -> new ArrayList<>()).add(i);
                        if (own[1].equals("place") || own[1].equals("member") && Data.getVarName(i).matches("(?i)geogra(phy|phie)|géographie")) {
                            where = i;
                        }
                    }
                }
                List<Integer> units = roles.getOrDefault("unit", List.of());
                List<Integer> vectors = roles.getOrDefault("vector", List.of());
                List<Integer> members = roles.getOrDefault("member", List.of());
                List<Integer> frequencies = roles.getOrDefault("frequency", List.of());
                if (known[3].equals("1") && !roles.isEmpty()) {

                    // Without one of them, a row may not say that it is in constant dollars.
                    boolean byRow = units.size() + vectors.size() + members.size() == Integer.parseInt(bound[1]);
                    String title = Json.text(Characteristic.getVariableChar(variable, "maplestats_title"));
                    Map<String, String> real = new HashMap<>();
                    for (String word : Options.words(Json.text(Characteristic.getVariableChar(variable, "maplestats_real")))) {
                        String[] pair = word.split("=", 2);
                        real.put(pair[0], pair.length == 2 ? pair[1] : "real");
                    }
                    Set<Integer> lengths = new LinkedHashSet<>();
                    Set<String> seen = new HashSet<>();
                    if (byRow) {
                        problems.clear();
                    }
                    for (long row = 1; row <= Data.getObsTotal(); row++) {
                        if (touse > 0 && Data.getNum(touse, row) != 1) {
                            continue;
                        }
                        for (int frequency : frequencies) {
                            int length = Basis.months(Data.getStr(frequency, row));
                            if (length != Basis.UNKNOWN) {
                                lengths.add(Math.max(1, length));
                            }
                        }
                        if (!byRow) {
                            continue;
                        }
                        String own = Data.getStr(units.get(0), row);
                        StringBuilder about = new StringBuilder();
                        for (int member : members) {
                            about.append(Data.getStr(member, row)).append("; ");
                        }
                        String vector = vectors.isEmpty() ? "" : String.format("%.0f", Data.getNum(vectors.get(0), row));
                        if (seen.add(own + '\n' + about + '\n' + vector)) {
                            problems.putIfAbsent(real.containsKey(vector) ? real.get(vector)
                                    : Basis.problem(own, about.toString(), title), own);
                        }
                    }
                    if (!lengths.isEmpty()) {
                        months = lengths.size() == 1 ? lengths.iterator().next() : Basis.MIXED;
                    }
                }
                int values = Data.getVarIndex(variable);
                for (long row = 1; where > 0 && Data.isVarTypeStr(where) && row <= Data.getObsTotal(); row++) {
                    if (!Missing.isMissing(Data.getNum(values, row)) && (touse < 1 || Data.getNum(touse, row) == 1)) {
                        places.add(Data.getStr(where, row));
                    }
                }
                places.removeAll(Set.of("", "Canada"));
                Macro.setLocal("ms_place" + place, inert(places.stream().limit(3).collect(Collectors.joining("; "))
                        + (places.size() > 3 ? "; ..." : "")));
                if (months == Basis.MIXED) {
                    throw new MapleStatsException(459, Text.of(
                            variable + " holds series of different frequencies: load each frequency by itself, or use if",
                            variable + " contient des séries de fréquences différentes : chargez chaque fréquence à part, ou utilisez if"));
                }
                if (months == Basis.UNKNOWN && local("letter").equals("d")) {
                    throw new MapleStatsException(459, Text.of(
                            variable + ": how long a period each value covers is not known; load more periods",
                            variable + " : la durée de la période de chaque valeur est inconnue ; chargez plus de périodes"));
                }
                boolean some = problems.size() > 1;
                if (named) {
                    problems.putIfAbsent("real", "");
                }
                Macro.setLocal(warning, inert(problems.entrySet().stream().filter(problem -> !problem.getKey().isEmpty())
                        .map(problem -> Basis.warning(variable, problem.getKey(), problem.getValue(), some))
                        .collect(Collectors.joining("; "))));
                spans.add(String.valueOf(Math.max(0, months)));
                twoEnds.add(known[2]);
            }
            Macro.setLocal("ms_spans", String.join(" ", spans));
            Macro.setLocal("ms_two_ends", String.join(" ", twoEnds));
        });
    }

    /** The members that tell a table's series apart, as value labels: graphs and tables show them. */
    private static void labelSeries(Frame frame) {
        if (local("ms_table").isEmpty() || CHOSEN_LABELS.isEmpty()
                || frame.columns.stream().noneMatch(column -> column.numeric && column.name.equals("vector_id"))) {
            return;
        }
        ValueLabel.createLabel("vector_id");
        CHOSEN.forEach((vector, members) -> {
            if (Long.parseLong(vector) <= MOST_LABELLED) {
                List<String> names = new ArrayList<>();
                members.values().forEach(name -> names.add(Json.text(name)));
                ValueLabel.setLabelValue("vector_id", Integer.parseInt(vector), inert(Shape.seriesLabel(String.join("; ", names))));
            }
        });
        ValueLabel.setVarValueLabel(Data.getVarIndex("vector_id"), "vector_id");
    }

    /** The citations to print: vectors of one table's release share a line. */
    static List<String> briefly(List<String> citations) {
        Map<String, List<String>> groups = new LinkedHashMap<>();
        for (String citation : citations) {
            groups.computeIfAbsent(VECTOR.matcher(citation).replaceFirst(""), key -> new ArrayList<>()).add(citation);
        }
        List<String> out = new ArrayList<>();
        groups.values().forEach(group -> out.add(group.size() == 1 ? group.get(0)
                : VECTOR.matcher(group.get(0)).replaceFirst(" " + group.size() + Text.of(" vectors.", " vecteurs."))));
        return out;
    }

    /** Whether limits say that rows are missing, rather than state a tool's usual caps. */
    static boolean isCut(Object limits) {
        return CUT.matcher(Json.text(limits)).find();
    }

    private static final Pattern NEWER = Pattern.compile("(?:Newer data exist|Des données plus récentes existent)[^.]*\\.");

    /** Keeps in `limits` only what the result left out; the rest of it goes to `remark`. */
    private static void splitLimits(Map<String, Object> provenance, boolean incomplete) {
        String said = Client.forPeople(Json.text(provenance.get("limits")));
        StringBuilder remark = new StringBuilder();
        Matcher newer = NEWER.matcher(said);
        if (newer.find()) {
            remark.append(newer.group());
            said = newer.replaceFirst("").replaceFirst("^[; ]+", "").trim();
        }
        boolean cut = incomplete || isCut(said) || CAPPED.matcher(said).find();
        if (!cut && !said.isEmpty()) {
            remark.append(remark.length() == 0 ? "" : " ").append(said);
        }
        provenance.put("limits", cut && !said.isEmpty() ? said : null);
        provenance.put("remark", remark.length() == 0 ? null : remark.toString());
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

    private static final Supplier<String> NO_VALUES =
            () -> Text.of("No values for these periods: ", "Aucune valeur pour ces périodes : ");

    // The server's note says it too, and then which periods the series has.
    private static final Pattern NO_OBSERVATIONS = Pattern.compile("^(No observations|Aucune observation)[^.]*\\. ?");

    /**
     * The series without a value for the periods asked for, taken out of a result that has others.
     *
     * <p>Left in, each would be a row without a date, or nothing at all with one variable per series.
     */
    private static List<String> empty(Object payload) {
        List<Object> series = Json.array(Json.object(payload).get("series"));
        Predicate<Object> without = item -> Json.object(item).get("context") instanceof Map
                && Json.object(item).get("observations") instanceof List
                && Json.array(Json.object(item).get("observations")).isEmpty();
        List<String> out = new ArrayList<>();
        if (series.stream().allMatch(without)) {
            return out;
        }
        for (Object item : series) {
            if (!without.test(item)) {
                continue;
            }
            Map<String, Object> context = Json.object(Json.object(item).get("context"));
            StringBuilder about = new StringBuilder("v" + Json.text(Json.object(item).get("vector_id"))
                    + " " + Json.text(context.get("series_title")));
            for (Object note : Json.array(context.get("notes"))) {
                Matcher said = NO_OBSERVATIONS.matcher(Json.text(note));
                if (said.find()) {
                    about.append(". ").append(said.replaceFirst(""));
                }
            }
            out.add(about.toString());
        }
        series.removeIf(without);
        return out;
    }

    private static void failOn(int rc, String what) {
        if (rc != 0) {
            throw new MapleStatsException(rc, what);
        }
    }

    /** "1 observation", "2 observations": both words are the same in French. */
    private static String counted(long count, String noun) {
        return count + " " + noun + (count == 1 ? "" : "s");
    }

    private static void load(Frame frame, Shape shape) {
        failOn(Data.setObsTotal(frame.rows), Text.of("could not make room for ", "impossible de réserver l'espace pour ")
                + counted(frame.rows, "observation"));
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
            Data.setVarLabel(index, inert(shape.labels.getOrDefault(column.source, column.source)));
            if (shape.identities.containsKey(column.source)) {
                Characteristic.setVariableChar(column.name, "maplestats_series", inert(shape.identities.get(column.source)));
            }
            if (shape.places.containsKey(column.source)) {
                Characteristic.setVariableChar(column.name, "maplestats_place", inert(shape.places.get(column.source)));
            }
            if (column.numeric && shape.basis.containsKey(column.source)) {
                Characteristic.setVariableChar(column.name, "maplestats_basis", inert(shape.basis.get(column.source)));
            }
            if (shape.titles.containsKey(column.source)) {
                Characteristic.setVariableChar(column.name, "note0", "1");
                Characteristic.setVariableChar(column.name, "note1", inert(shape.titles.get(column.source)));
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

    /**
     * A tool's result. When the server had to leave out periods to keep its answer small, the
     * vectors are asked for in two halves, and those again in halves if need be. The periods left
     * out of a single vector are asked for by their dates.
     */
    private static Object fetch(String tool, Map<String, Object> arguments) throws IOException {
        Object answer = Tidy.resolveSharedNotes(client().run(tool, arguments));
        List<Object> ids = arguments.get("vector_ids") instanceof List ? Json.array(arguments.get("vector_ids")) : List.of();
        if (tool.equals("boc_get_observations") && BANK_CUT.matcher(limits(answer)).find()) {
            return withOlderDates(arguments, answer);
        }
        if (ids.isEmpty() || !TRIMMED.matcher(limits(answer)).find()) {
            return answer;
        }

        // The rows to load are the computed ones: the published ones left out are not missed.
        List<Object> series = Json.array(joined(answer, Map.of()).get("series"));
        if (!limits(answer).contains("transformed") && !series.isEmpty()
                && series.stream().noneMatch(item -> Json.object(Json.object(item).get("transformed")).isEmpty())) {
            Json.object(Json.object(answer).get("provenance")).put("limits", untrimmed(limits(answer)));
            return answer;
        }
        if (ids.size() == 1) {
            return withOlder(arguments, answer);
        }
        Map<String, Object> half = new LinkedHashMap<>(arguments);
        half.put("vector_ids", new ArrayList<>(ids.subList(0, ids.size() / 2)));
        Object first = fetch(tool, half);
        half.put("vector_ids", new ArrayList<>(ids.subList(ids.size() / 2, ids.size())));
        return joined(first, fetch(tool, half));
    }

    // The largest pages to ask for, best first: each tool has its own limit, and refuses more.
    private static final List<Long> SIZES = List.of(5000L, 1000L, 500L, 200L, 100L);
    private static final int MOST_PAGES = 60;

    /** The option of a tool that limits how many rows it gives, or null when it has none. */
    private static String countOption(Map<String, Object> options) {
        return Stream.of("limit", "max_rows", "rows", "result_record_count").filter(name -> name.equals("limit")
                ? options.containsKey(name) : "integer".equals(Json.object(options.get(name)).get("type"))).findFirst().orElse(null);
    }

    /** Whether a result that does not say if it is whole came back as long as the tool's own limit. */
    private static boolean mayHaveMore(String tool, Map<String, Object> arguments, Object payload) {
        List<Object> rows = Tidy.listed(payload);
        Map<String, Object> options;
        try {
            options = Json.object(Json.object(client().describe(tool).get("inputSchema")).get("properties"));
        } catch (MapleStatsException error) {
            return true;
        }
        String count = countOption(options);
        if (count == null) {
            return false;
        }
        Object asked = arguments.containsKey(count) ? arguments.get(count) : Json.object(options.get(count)).get("default");
        return rows == null || !(asked instanceof Long) || rows.size() >= (Long) asked;
    }

    /** Two texts as one, with a period between them when the first has no end mark. */
    static String sentences(String first, String second) {
        String mark = first.isEmpty() || second.isEmpty() ? "" : first.matches("(?s).*[.!?]") ? " " : ". ";
        return first + mark + (mark.equals(". ") ? Client.capital(second) : second);
    }

    /** The result with all the rows that match: from larger answers, then page by page. */
    private static Object everyRow(String tool, Map<String, Object> arguments, Object first) {
        long total = Tidy.matched(first);

        // Some tools say that there are more rows, not how many: pages are read until one says it is the last.
        boolean open = total == 0 && Tidy.cut(first);
        if (open) {
            total = Long.MAX_VALUE;
        }
        if (total == 0) {
            return first;
        }
        Map<String, Object> options = Json.object(Json.object(client().describe(tool).get("inputSchema")).get("properties"));
        String count = countOption(options);
        if (count == null) {
            return first;
        }

        // Beside rows, start is the first row to give; elsewhere it is a date.
        String place = options.containsKey("offset") ? "offset" : options.containsKey("result_offset") ? "result_offset"
                : count.equals("rows") && options.containsKey("start") ? "start" : "";
        boolean pages = !place.isEmpty();
        List<Object> rows = Tidy.listed(first);
        Map<String, Object> next = new LinkedHashMap<>(arguments);
        long start = arguments.get(place) instanceof Long ? (Long) arguments.get(place) : 0;
        long size = Math.min(SIZES.get(0), total);
        boolean accepted = false;

        // Cut to the server's budget, the first page may lack its first rows: they are asked for again.
        boolean again = pages && TRIMMED.matcher(limits(first)).find();
        if (again) {
            size = Math.min(size, rows.size());
            rows.clear();
            accepted = true;
        }
        for (int page = 0; page < MOST_PAGES && start + rows.size() < total; page++) {
            next.put(count, size);
            if (pages) {
                next.put(place, start + rows.size());
            }
            Object answer;
            try {
                answer = client().run(tool, next);
            } catch (MapleStatsException refused) {
                long asked = size;
                size = SIZES.stream().filter(smaller -> smaller < asked).findFirst().orElse(0L);

                // A page too large is a wrong argument. Any other error, such as a source that is
                // down, would leave a first page that passes for the whole.
                if (refused.rc != MapleStatsException.TOOL || accepted || !Set.of("", "invalid_input").contains(refused.code)) {
                    throw refused;
                }
                if (size == 0) {
                    break;
                }
                continue;
            }
            List<Object> more = Tidy.listed(answer);

            // Cut to the server's budget, a page may have lost its first rows rather than its last.
            if (TRIMMED.matcher(limits(answer)).find()) {
                if (!pages) {
                    return more != null && more.size() > rows.size() ? answer : first;
                }
                if (size <= 1) {
                    break;
                }
                size /= 2;
                accepted = true;
                continue;
            }
            if (more == null || more.isEmpty()) {
                break;
            }
            accepted = true;
            if (!pages) {
                return more.size() > rows.size() ? answer : first;
            }
            rows.addAll(more);
            if (open && !Tidy.cut(answer)) {
                Tidy.setWhole(first);
                break;
            }
        }
        Map<String, Object> fields = Json.object(first);
        for (String returned : Tidy.RETURNED) {
            fields.computeIfPresent(returned, (name, value) -> (long) rows.size());
        }
        Map<String, Object> provenance = Json.object(fields.get("provenance"));
        if (again) {
            provenance.put("limits", untrimmed(limits(first)));
        }
        if ((open ? !Tidy.cut(first) : rows.size() >= total - start) && provenance.containsKey("limits")) {
            String left = PLACE.matcher(CAPPED.matcher(limits(first)).replaceFirst("").trim()).replaceAll("").trim();
            provenance.put("limits", left.isEmpty() ? null : left);
        }
        return first;
    }

    /** The Bank's series with the dates before the ones the server had room for. */
    private static Object withOlderDates(Map<String, Object> arguments, Object answer) throws IOException {
        Map<String, Object> whole = Json.object(answer);
        Map<String, Object> provenance = Json.object(whole.get("provenance"));
        String limits = limits(answer);
        String kept = BANK_CUT.matcher(limits).replaceAll("").replaceAll(" +", " ").trim();
        if (whole.get("transformed") != null) {

            // The rows to load are the computed ones: the published ones left out are not missed.
            if (!limits.contains("`transformed")) {
                provenance.put("limits", kept.isEmpty() ? null : kept);
            }
            return answer;
        }
        List<Object> observations = Json.array(whole.get("observations"));
        if (observations.size() < 2 || arguments.keySet().stream().anyMatch(name -> name.startsWith("recent_"))) {
            return answer;
        }

        // The Bank lists its dates forwards, and backwards when asked for the latest ones.
        Comparator<Object> byDate = Comparator.comparing(row -> Json.text(Json.object(row).get("ref_date")));
        String first = Json.text(Json.object(observations.stream().min(byDate).get()).get("ref_date"));
        Map<String, Object> before = new LinkedHashMap<>(arguments);
        before.remove("recent");
        before.putIfAbsent("start_date", "1800-01-01");
        before.put("end_date", LocalDate.parse(first).minusDays(1).toString());
        Object older = fetch("boc_get_observations", before);
        List<Object> all = new ArrayList<>(Json.array(Json.object(older).get("observations")));
        all.addAll(observations);
        all.sort(byDate);
        if (arguments.get("recent") instanceof Long && all.size() > (Long) arguments.get("recent")) {
            all = new ArrayList<>(all.subList(all.size() - ((Long) arguments.get("recent")).intValue(), all.size()));
        }
        whole.put("observations", all);
        Matcher still = BANK_CUT.matcher(limits(older));
        if (still.find()) {
            kept = (kept + " " + limits(older).substring(still.start()).trim()).trim();
        }
        provenance.put("limits", kept.isEmpty() ? null : kept);
        return whole;
    }

    /** One vector with the periods before the ones the server had room for. */
    private static Object withOlder(Map<String, Object> arguments, Object answer) throws IOException {
        Map<String, Object> whole = joined(answer, Map.of());
        List<Object> series = Json.array(whole.get("series"));

        // A change or an average computed in two parts would be wrong where they meet.
        Set<String> plain = Set.of("vector_ids", "latest_n", "start_ref_period", "end_ref_period", "lang");
        if (series.size() != 1 || !plain.containsAll(arguments.keySet())) {
            return answer;
        }
        Map<String, Object> newest = Json.object(series.get(0));
        List<Object> observations = new ArrayList<>(Json.array(newest.get("observations")));
        if (observations.isEmpty()) {
            return answer;
        }
        String from = Json.text(arguments.getOrDefault("start_ref_period", "1800-01-01"));
        LocalDate start = LocalDate.parse(from + "-01-01".substring(Math.min(6, Math.max(0, from.length() - 4))));
        LocalDate end = LocalDate.parse(Json.text(Json.object(observations.get(0)).get("ref_period"))).minusDays(1);
        if (end.isBefore(start)) {
            return answer;
        }
        Map<String, Object> before = new LinkedHashMap<>(arguments);
        before.remove("latest_n");
        before.put("start_ref_period", start.toString());
        before.put("end_ref_period", end.toString());
        Map<String, Object> older = joined(fetch("wds_get_data_by_reference_period_range", before), Map.of());
        if (Json.array(older.get("series")).size() != 1) {
            return answer;
        }
        observations.addAll(0, Json.array(Json.object(Json.array(older.get("series")).get(0)).get("observations")));
        if (arguments.get("latest_n") instanceof Long) {
            int extra = (int) Math.max(0, observations.size() - (Long) arguments.get("latest_n"));
            observations = new ArrayList<>(observations.subList(extra, observations.size()));
        }
        newest.put("observations", observations);
        String limits = limits(answer);
        Matcher trimmed = TRIMMED.matcher(limits);
        String kept = trimmed.find() ? limits.substring(0, trimmed.start()).trim() : limits;
        if (TRIMMED.matcher(limits(older)).find()) {
            kept = (kept + " " + limits(older)).trim();
        }
        Json.object(whole.get("provenance")).put("limits", kept.isEmpty() ? null : kept);
        return whole;
    }

    /** The limits without the sentences on what the server's size budget cut, or null. */
    private static String untrimmed(String limits) {
        Matcher trimmed = TRIMMED.matcher(limits);
        String kept = trimmed.find() ? limits.substring(0, trimmed.start()).trim() : limits;
        return kept.isEmpty() ? null : kept;
    }

    private static String limits(Object answer) {
        return Json.text(Json.object(Json.object(answer).get("provenance")).get("limits"));
    }

    /** Two answers of the same tool as one: every series and failure, and the limits of both. */
    static Map<String, Object> joined(Object first, Object second) {
        List<Object> series = new ArrayList<>();
        List<Object> failed = new ArrayList<>();
        for (Object answer : List.of(first, second)) {
            Map<String, Object> fields = Json.object(answer);
            boolean several = fields.get("series") instanceof List && !Json.array(fields.get("series")).isEmpty();
            if (several) {
                series.addAll(Json.array(fields.get("series")));
            } else if (fields.get("context") instanceof Map) {
                Map<String, Object> one = new LinkedHashMap<>(fields);
                one.keySet().removeAll(List.of("series", "failed", "provenance"));
                series.add(one);
            }
            if (fields.get("failed") instanceof List) {
                failed.addAll(Json.array(fields.get("failed")));
            }
        }
        Map<String, Object> provenance = new LinkedHashMap<>(Json.object(Json.object(first).get("provenance")));
        if (!limits(second).isEmpty() && !limits(second).equals(limits(first))) {
            provenance.put("limits", sentences(limits(first), limits(second)));
        }
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("series", series);
        out.put("failed", failed);
        out.put("provenance", provenance);
        return out;
    }

    /** The file that keeps this call's result, or null without cache() or MAPLESTATS_CACHE. */
    private static Cache cache(String tool) {
        Map<String, String> options = new LinkedHashMap<>(Options.parse(local("options")));
        if (!local("all").isEmpty()) {
            options.put("all", "");
        }

        // Dates worked out from today's would name another file tomorrow: what was typed does not.
        if (!local("ms_period").isEmpty()) {
            options.keySet().removeAll(Set.of("start_ref_period", "end_ref_period", "start_date", "end_date"));
            options.put("period", local("ms_period"));
        }
        return cache(tool, options);
    }

    private static Cache cache(String tool, Map<String, String> given) {
        String folder = local("ms_cache").isEmpty() ? setting("MAPLESTATS_CACHE", "") : local("ms_cache");
        if (folder.isEmpty()) {
            return null;
        }
        Map<String, String> options = new LinkedHashMap<>(given);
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
        return guarded(() -> {
            List<Object> kept = keptSources();
            result("ms_sources", Json.write(kept));
            Macro.setLocal("ms_lang", Text.french ? "fr" : "en");
            result("ms_read", kept.isEmpty() ? "" : Json.text(Json.object(kept.get(0)).get("read")));
        });
    }

    /** After append or merge: the sources of both datasets, for `maplestats cite`. */
    public static int join(String[] args) {
        return guarded(() -> keepSources(Cite.join(
                Json.array(Json.parse(local("ms_before"))), Json.array(Json.parse(local("ms_after"))))));
    }

    public static int cite(String[] args) {
        return guarded(() -> {
            List<Object> sources = Cite.grouped(keptSources());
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
            List<String> seriesNotes, List<String> flags, List<String> empty, List<String> failed,
            Map<String, Object> provenance) {
        List<String> notes = new ArrayList<>(citations);
        notes.add(Text.of("Fetched with", "Obtenu avec") + " maplestats " + Client.VERSION + ": " + tool + " " + Json.write(arguments)
                + ", " + Json.text(provenance.get("queried_at")));
        if (provenance.get("licence") != null) {
            notes.add(Text.of("Licence: ", "Licence : ") + provenance.get("licence"));
        }
        notes.addAll(computed);
        seriesNotes.forEach(note -> notes.add("Note: " + note));
        flags.forEach(flag -> notes.add(Text.of("Quality flag, ", "Indicateur de qualité, ") + flag));
        empty.forEach(series -> notes.add(NO_VALUES.get() + series));
        failed.forEach(series -> notes.add("Not returned: " + series));
        if (provenance.get("limits") != null) {
            notes.add("Limits: " + provenance.get("limits"));
        }
        if (provenance.get("remark") != null) {
            notes.add("Note: " + provenance.get("remark"));
        }
        Json.array(provenance.get("caveats")).forEach(caveat -> notes.add(Text.of("Caution: ", "Mise en garde : ") + Json.text(caveat)));
        Characteristic.setDtaChar("note0", String.valueOf(notes.size()));
        for (int i = 0; i < notes.size(); i++) {
            // `notes` stops with r(132) on a backtick, which opens a macro in Stata, and
            // drops "$US", a global macro.
            Characteristic.setDtaChar("note" + (i + 1), inert(notes.get(i)));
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
            result("ms_tools", String.join(" ", tools));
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
        if (tool.matches("[a-z0-9_]+")) {
            tools.add(tool);
        }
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
            boolean memory = tool.isEmpty();
            Map<String, Object> arguments;
            if (memory) {
                tool = Json.text(Characteristic.getDtaChar("maplestats_tool"));
                if (tool.isEmpty()) {
                    throw new MapleStatsException(MapleStatsException.SYNTAX, Text.of(
                            "the data in memory were not loaded by maplestats; type maplestats code and a tool's name",
                            "les données en mémoire n'ont pas été chargées par maplestats ; tapez maplestats code et le nom d'un outil"));
                }
                if (!Json.text(Characteristic.getDtaChar("maplestats_joined")).isEmpty()) {
                    throw new MapleStatsException(MapleStatsException.SYNTAX, Text.of(
                            "the data in memory come from more than one call (append, merge or all), and a script fetches"
                                    + " one; type maplestats code, a tool's name and its options for each",
                            "les données en mémoire viennent de plus d'un appel (append, merge ou all), et un script n'en"
                                    + " fait qu'un ; tapez maplestats code, le nom d'un outil et ses options pour chacun"));
                }
                arguments = Json.object(Json.parse(Characteristic.getDtaChar("maplestats_arguments")));
                result("tool", tool);
            } else {
                arguments = client().arguments(tool, local("options"));
            }
            Map<String, Object> result = client().code(tool, arguments, local("language"));
            List<Object> scripts = Json.array(result.get("scripts"));
            if (scripts.isEmpty()) {
                // The notes say why, such as a language that cannot repeat a computed value.
                StringBuilder why = new StringBuilder();
                Json.array(result.get("notes")).forEach(note -> why.append(' ').append(Json.text(note)));
                throw new MapleStatsException(MapleStatsException.TOOL,
                        Text.of("there is no such script for this call.", "il n'y a pas de tel script pour cet appel.") + why);
            }
            output(Json.text(Json.object(scripts.get(0)).get("code")));
            if (!Json.text(result.get("method")).isEmpty()) {
                paragraph(0, Text.of("Method: ", "Méthode : ") + plain(result.get("method")));
            }
            for (Object note : Json.array(result.get("notes"))) {
                paragraph(0, Text.of("Note: ", "Note : ") + plain(note));
            }
            String deflated = memory ? Json.text(Characteristic.getDtaChar("maplestats_deflated")) : "";
            if (!deflated.isEmpty()) {
                paragraph(0, "{err:" + Text.of(
                        "The script does not make " + deflated + ", nor fetch the Consumer Price Index they need"
                                + " (table 18-10-0004): add your maplestats deflate line after it.",
                        "Le script ne crée pas " + deflated + " et n'obtient pas l'indice des prix à la consommation"
                                + " qu'il leur faut (tableau 18-10-0004) : ajoutez-y votre ligne maplestats deflate.") + "}");
            }
            String periods = memory ? Json.text(Characteristic.getDtaChar("maplestats_kept")) : "";
            if (!periods.isEmpty()) {
                paragraph(0, "{err:" + Text.of("The script fetches every period from the first to the last; the data in"
                        + " memory keep only " + periods + ".", "Le script obtient toutes les périodes, de la première à la"
                        + " dernière ; les données en mémoire ne gardent que " + periods + ".") + "}");
            }
            result("ms_source_url", Json.text(result.get("source_url")));
            result("ms_method", Json.text(result.get("method")));
            result("ms_packages",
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
