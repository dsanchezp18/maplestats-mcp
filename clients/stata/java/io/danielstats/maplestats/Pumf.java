package io.danielstats.maplestats;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.UncheckedIOException;
import java.nio.charset.Charset;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.zip.ZipEntry;
import java.util.zip.ZipException;
import java.util.zip.ZipFile;

/**
 * Public use microdata files: the catalogue in pumf.json, and how to read the files in a survey's
 * zip, which are text with fixed columns or a CSV, described by Stata's own .dct and .do files or
 * by a codebook. Nothing in a zip is run: its .do files are read for the labels they define.
 */
final class Pumf {
    private Pumf() {}

    // Statistics Canada writes these files in Windows' character set.
    private static final Charset WINDOWS = Charset.forName("windows-1252");

    private static final Map<String, Object> CATALOGUE = catalogue();

    private static Map<String, Object> catalogue() {
        try (InputStream in = Pumf.class.getResourceAsStream("/pumf.json")) {
            return Json.object(Json.parse(new String(in.readAllBytes(), StandardCharsets.UTF_8)));
        } catch (IOException error) {
            throw new UncheckedIOException(error);
        }
    }

    // The catalogue -------------------------------------------------------------

    static List<Map<String, Object>> surveys() {
        return objects(CATALOGUE.get("surveys"));
    }

    /** Surveys whose files exist and that no one has checked with this loader. */
    static List<Map<String, Object>> others() {
        return objects(CATALOGUE.get("others"));
    }

    private static List<Map<String, Object>> objects(Object list) {
        List<Map<String, Object>> out = new ArrayList<>();
        Json.array(list).forEach(item -> out.add(Json.object(item)));
        return out;
    }

    static Map<String, Object> survey(String typed) {
        String name = typed.trim().toLowerCase(Locale.ROOT);
        for (Map<String, Object> survey : surveys()) {
            if (survey.get("name").equals(name)) {
                return survey;
            }
        }
        for (Map<String, Object> other : others()) {
            if (name.equals(other.get("name"))) {
                throw new MapleStatsException(MapleStatsException.SYNTAX, Text.of(
                        name + " (" + title(other) + ") is known, but maplestats cannot load it yet; its page: "
                                + other.get("page"),
                        name + " (" + title(other) + ") est connue, mais maplestats ne sait pas encore la charger ; sa page : "
                                + other.get("page")));
            }
        }
        throw new MapleStatsException(MapleStatsException.SYNTAX, Text.of(
                "no survey named " + name + "; type maplestats pumf for the list, or maplestats pumf search and a word",
                "aucune enquête nommée " + name + " ; tapez maplestats pumf pour la liste, ou maplestats pumf search et un mot"));
    }

    static String title(Map<String, Object> item) {
        return Json.text(item.get(Text.of("en", "fr")));
    }

    /** The names of a survey's files, such as individuals and hierarchical; the first loads by default. */
    static Map<String, Object> files(Map<String, Object> survey) {
        return Json.object(survey.get("files"));
    }

    /** The releases of one file, oldest first, each with what the survey and the file say of all. */
    static List<Map<String, Object>> releases(Map<String, Object> survey, String file) {
        List<Map<String, Object>> out = new ArrayList<>();
        for (Map<String, Object> release : objects(survey.get("releases"))) {
            if (release.getOrDefault("file", files(survey).keySet().iterator().next()).equals(file)) {
                Map<String, Object> whole = new LinkedHashMap<>(survey);
                whole.remove("releases");
                whole.remove("files");
                whole.putAll(Json.object(files(survey).get(file)));
                whole.putAll(release);
                whole.put("file", file);
                out.add(whole);
            }
        }
        out.sort((a, b) -> Long.compare((Long) a.get("year"), (Long) b.get("year")));
        return out;
    }

    // What is loaded ------------------------------------------------------------

    /** One file to read: a survey's year, or a month of it. */
    static final class Part {
        final Map<String, Object> release;
        final int year;

        /** 1 to 12, or 0 for a survey of a whole year. */
        final int month;
        final String url;
        Path file;

        Part(Map<String, Object> release, int year, int month, String url) {
            this.release = release;
            this.year = year;
            this.month = month;
            this.url = url;
        }

        String text(String key) {
            return Json.text(release.get(key));
        }

        String period() {
            return month == 0 ? String.valueOf(year) : String.format("%d-%02d", year, month);
        }

        /** The file's name in the cache: one for each address. */
        String cached() {
            String end = url.contains("borealisdata") && text("format").equals("dta") ? ".dta" : ".zip";
            String period = url.equals(text("url")) || month == 0 ? String.valueOf(year) : period();
            return "pumf_" + text("name") + "_" + text("file") + "_" + period + end;
        }

        Pattern pattern(String key) {
            return Pattern.compile(text(key).replace("{yy}", String.format("%02d", year % 100))
                    .replace("{mm}", String.format("%02d", month)).replace("{year}", String.valueOf(year)),
                    Pattern.CASE_INSENSITIVE);
        }
    }

    /** A variable of a text file: its name, and its place on the line or in the CSV's row. */
    static final class Column {
        final String name;
        final int start;
        final int end;
        int decimals;

        // What the first reading of the file finds.
        boolean text;
        boolean fraction;
        double low;
        double high;
        int width = 1;
        int index;

        Column(String name, int start, int end) {
            this.name = name;
            this.start = start;
            this.end = end;
        }

        String of(String line) {
            return start >= line.length() ? "" : line.substring(start, Math.min(end, line.length())).trim();
        }

        void see(String value) {
            if (value.isEmpty() || value.equals(".")) {
                return;
            }
            int bytes = value.length() * 3 > width ? value.getBytes(StandardCharsets.UTF_8).length : 0;
            width = Math.max(width, bytes);
            if (text) {
                return;
            }
            double number = number(value);
            if (Double.isNaN(number)) {
                text = true;
                return;
            }
            fraction |= number != Math.rint(number);
            low = Math.min(low, number);
            high = Math.max(high, number);
        }
    }

    /** The number a text holds, or NaN when it holds none, or one too long for a double. */
    static double number(String value) {
        boolean minus = value.charAt(0) == '-';
        boolean point = false;
        boolean any = false;
        int digits = 0;
        long whole = 0;
        for (int i = minus || value.charAt(0) == '+' ? 1 : 0; i < value.length(); i++) {
            char c = value.charAt(i);
            if (c >= '0' && c <= '9') {
                any = true;
                digits += digits > 0 || c > '0' ? 1 : 0;
                whole = digits > 15 ? whole : whole * 10 + c - '0';
            } else if (c == '.' && !point) {
                point = true;
            } else {
                return value.matches("[-+]?[0-9.]+[eE][-+]?[0-9]+") ? Double.parseDouble(value) : Double.NaN;
            }
        }
        if (!any) {
            return Double.NaN;
        }
        if (point) {
            return Double.parseDouble(value);
        }

        // An identifier of more digits than a double holds stays as text.
        return digits > 15 ? Double.NaN : minus ? -whole : whole;
    }

    /** What the cards say of the variables. */
    static final class Cards {
        final List<Column> columns = new ArrayList<>();
        final Map<String, String> labels = new LinkedHashMap<>();

        /** The codes of each set, and the set of each variable. */
        final Map<String, Map<Double, String>> codes = new LinkedHashMap<>();
        final Map<String, String> sets = new LinkedHashMap<>();
    }

    private static final Pattern FIXED = Pattern.compile(
            "^\\s*(?:(?:str\\d*|byte|int|long|float|double)\\s+)?([A-Za-z_]\\w*)\\s+(\\d+)\\s*(?:-\\s*(\\d+))?\\s*$",
            Pattern.MULTILINE | Pattern.CASE_INSENSITIVE);
    private static final Pattern COLUMN = Pattern.compile(
            "_column\\((\\d+)\\)\\s*(?:(?:str\\d*|byte|int|long|float|double)\\s+)?([A-Za-z_]\\w*)\\s+%(\\d+)(?:\\.\\d+)?[a-z]+"
                    + "[ \\t]*(?:\"([^\"]*)\")?", Pattern.CASE_INSENSITIVE);
    private static final Pattern VARIABLE = Pattern.compile(
            "\\blab(?:el)?\\s+var(?:iable)?\\s+(\\w+)\\s+`?\"([^\"]*)\"", Pattern.CASE_INSENSITIVE);
    private static final Pattern DEFINE = Pattern.compile("\\blab(?:el)?\\s+def(?:ine)?\\s+(\\w+)", Pattern.CASE_INSENSITIVE);
    private static final Pattern CODE = Pattern.compile("\\G(?:\\s|///[^\\n]*)*(-?\\d+(?:\\.\\d+)?)\\s*`?\"([^\"]*)\"'?");
    private static final Pattern VALUES = Pattern.compile(
            "\\blab(?:el)?\\s+val(?:ues)?\\s+([\\w \\t]+?)[ \\t]+(\\w+)[ \\t]*;?[ \\t]*$",
            Pattern.CASE_INSENSITIVE | Pattern.MULTILINE);

    static void dictionary(String text, Cards cards) {
        for (Matcher found = COLUMN.matcher(text); found.find();) {
            int start = Integer.parseInt(found.group(1)) - 1;
            String name = lower(found.group(2));
            cards.columns.add(new Column(name, start, start + Integer.parseInt(found.group(3))));
            if (found.group(4) != null) {
                cards.labels.put(name, found.group(4).trim());
            }
        }
        if (cards.columns.isEmpty()) {
            for (Matcher found = FIXED.matcher(text); found.find();) {
                int start = Integer.parseInt(found.group(2));
                int end = found.group(3) == null ? start : Integer.parseInt(found.group(3));
                cards.columns.add(new Column(lower(found.group(1)), start - 1, end));
            }
        }
    }

    static void labels(String text, Cards cards) {
        for (Matcher found = VARIABLE.matcher(text); found.find();) {
            cards.labels.put(lower(found.group(1)), found.group(2).trim());
        }
        for (Matcher found = DEFINE.matcher(text); found.find();) {
            Map<Double, String> set = cards.codes.computeIfAbsent(lower(found.group(1)), key -> new LinkedHashMap<>());
            Matcher code = CODE.matcher(text);
            for (int from = found.end(); code.find(from); from = code.end()) {
                set.put(Double.valueOf(code.group(1)), code.group(2).trim());
            }
        }
        for (Matcher found = VALUES.matcher(text); found.find();) {
            for (String name : found.group(1).trim().split("\\s+")) {
                cards.sets.put(lower(name), lower(found.group(2)));
            }
        }
    }

    /** The Labour Force Survey's codebook: a row for each variable, then one for each of its codes. */
    static void codebook(String text, Cards cards) {
        String name = "";
        for (List<String> row : Download.Csv.rows(text)) {
            if (row.size() < 6) {
                continue;
            }
            String code = row.get(3).trim();
            String label = row.get(Text.french ? 5 : 4).trim();
            if (row.get(0).trim().matches("\\d+")) {
                name = lower(code);
                cards.labels.put(name, label);
                cards.sets.put(name, name);
                cards.codes.put(name, new LinkedHashMap<>());
            } else if (!name.isEmpty() && !label.isEmpty() && code.matches("-?\\d+")) {
                cards.codes.get(name).put(Double.valueOf(code), label);
            }
        }
    }

    private static String lower(String name) {
        return name.trim().toLowerCase(Locale.ROOT);
    }

    // The zip -------------------------------------------------------------------

    /** Names that are not in UTF-8 are common in these zips, and Java stops at them unless told. */
    static ZipFile open(Path zip) throws IOException {
        try {
            return new ZipFile(zip.toFile(), StandardCharsets.ISO_8859_1);
        } catch (ZipException error) {
            throw new MapleStatsException(MapleStatsException.TOOL, Text.of(
                    zip + " is not a whole zip file; download it again with the option refresh",
                    zip + " n'est pas un fichier zip complet ; téléchargez-le de nouveau avec l'option refresh"));
        }
    }

    private static String base(ZipEntry entry) {
        return entry.getName().substring(entry.getName().lastIndexOf('/') + 1);
    }

    /** The file whose name a pattern finds, or null; Stata's own cards come before SAS's of the same name. */
    static ZipEntry find(ZipFile zip, Pattern name) {
        ZipEntry out = null;
        for (ZipEntry entry : Collections.list(zip.entries())) {
            if (!entry.isDirectory() && name.matcher(base(entry)).matches()
                    && (out == null || lower(entry.getName()).contains("stata") && !lower(out.getName()).contains("stata"))) {
                out = entry;
            }
        }
        return out;
    }

    static ZipEntry data(ZipFile zip, Part part) {
        ZipEntry found = find(zip, part.pattern("data"));
        if (found == null) {
            throw new MapleStatsException(MapleStatsException.TOOL, Text.of(
                    "the zip has no data file of " + part.text("name") + " " + part.period() + " (" + part.text("file") + ")",
                    "le zip ne contient pas de fichier de données de " + part.text("name") + " " + part.period()
                            + " (" + part.text("file") + ")"));
        }
        return found;
    }

    private static String text(ZipFile zip, ZipEntry entry) throws IOException {
        try (InputStream in = zip.getInputStream(entry)) {
            byte[] bytes = in.readAllBytes();
            String text = new String(bytes, StandardCharsets.UTF_8);
            return (text.indexOf('\uFFFD') >= 0 ? new String(bytes, WINDOWS) : text).replace("\uFEFF", "").replace("\r", "");
        }
    }

    /** The layout and labels of a data file, in the language asked for where the zip has it. */
    static Cards cards(ZipFile zip, Part part, ZipEntry data) throws IOException {
        Cards cards = new Cards();
        if (!part.text("codebook").isEmpty()) {
            ZipEntry codebook = find(zip, part.pattern("codebook"));
            if (codebook != null) {
                codebook(text(zip, codebook), cards);
            }
            return cards;
        }
        String stem = part.text("stem") + part.text(Text.of("stem_en", "stem_fr"));
        if (stem.isEmpty()) {
            stem = Pattern.quote(base(data).replaceAll("\\.[^.]*$", ""));
        }
        ZipEntry layout = find(zip, pattern(stem + "\\.(dct|lay)"));
        if (layout == null) {
            throw new MapleStatsException(MapleStatsException.TOOL, Text.of(
                    "the zip has no Stata dictionary for " + base(data), "le zip n'a pas de dictionnaire Stata pour " + base(data)));
        }
        dictionary(text(zip, layout), cards);
        String labels = part.text(Text.of("labels_en", "labels_fr"));
        for (ZipEntry entry : Collections.list(zip.entries())) {
            boolean own = labels.isEmpty()
                    ? pattern(stem.replace("(_PUMF)?", "") + "_(" + Text.of("lbe|vale", "lbf|valf") + "|fmt)\\.do").matcher(base(entry)).matches()
                    : pattern(labels).matcher(base(entry)).matches();

            // The census has a folder for each language, with files of the same name in both.
            if (own && !lower(entry.getName()).contains(Text.of("fran", "english"))) {
                labels(text(zip, entry), cards);
            }
        }
        return cards;
    }

    private static Pattern pattern(String name) {
        return Pattern.compile(name, Pattern.CASE_INSENSITIVE);
    }

    interface Lines {
        void read(Row row, long number) throws IOException;
    }

    /** One record: its text in a column. */
    interface Row {
        String get(Column column);
    }

    /** Hands over each record of a text file; `columns` gets the header's names when it is a CSV. */
    static void read(ZipFile zip, ZipEntry entry, List<Column> columns, Lines reader) throws IOException {
        try (BufferedReader in = new BufferedReader(new InputStreamReader(zip.getInputStream(entry), WINDOWS), 1 << 16)) {
            long number = 0;
            if (lower(entry.getName()).endsWith(".csv")) {
                Download.Csv rows = new Download.Csv(in);
                List<String> header = rows.next();
                if (columns.isEmpty()) {
                    for (int i = 0; header != null && i < header.size(); i++) {
                        columns.add(new Column(lower(header.get(i).replace("\u00EF\u00BB\u00BF", "")), i, i + 1));
                    }
                }
                for (List<String> row = rows.next(); row != null; row = rows.next()) {
                    if (row.size() > 1) {
                        List<String> cells = row;
                        reader.read(column -> column.start < cells.size() ? cells.get(column.start).trim() : "", ++number);
                    }
                }
                return;
            }
            for (String line = in.readLine(); line != null; line = in.readLine()) {
                if (!line.isBlank() && line.charAt(0) != '\u001A') {
                    String record = line;
                    reader.read(column -> column.of(record), ++number);
                }
            }
        }
    }

    // Codes ---------------------------------------------------------------------

    private static final Pattern NO_ANSWER = Pattern.compile(
            "valid skip|not stated|not applicable|refus|don.?t know|enchaînement valide|non déclaré|sans objet|ne s.applique pas|ne sai[ts] pas",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);

    /** The codes of an amount or a count: its only labelled values say that there is no answer. */
    static Set<Double> noAnswer(Map<Double, String> codes) {
        boolean every = !codes.isEmpty() && codes.values().stream().allMatch(label -> NO_ANSWER.matcher(label).find());
        return new LinkedHashSet<>(every ? codes.keySet() : Set.of());
    }

    /** Words of keep(), which may hold * and ?, as one pattern. */
    static Pattern wanted(List<String> words) {
        StringBuilder out = new StringBuilder();
        for (String word : words) {
            out.append(out.length() == 0 ? "" : "|").append(lower(word).replaceAll("[^a-z0-9_*?]", "")
                    .replace("*", "\\w*").replace("?", "\\w"));
        }
        return Pattern.compile(out.toString());
    }
}
