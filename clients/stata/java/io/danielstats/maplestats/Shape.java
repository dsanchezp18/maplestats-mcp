package io.danielstats.maplestats;

import java.math.BigInteger;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.function.Supplier;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import java.util.regex.Pattern;

/**
 * A result's rows as an analysis dataset: the main variables with short names and labels, and,
 * when asked, one variable per series.
 */
public final class Shape {
    /** Fields that name a series, best first. */
    static final List<String> SERIES = Arrays.asList("vector_id", "series_id", "series_name", "series");

    /** Fields that date a row, best first. */
    static final List<String> TIME =
            Arrays.asList("ref_period", "ref_date", "reference_period", "period", "date", "month", "quarter", "year");

    /** What is kept of a Statistics Canada series, which comes with some 30 fields a row. */
    private static final List<String> MAIN = Arrays.asList(
            "vector_id", "ref_period", "ref_period_span", "value", "level", "context.series_title", "context.geography", "context.unit",
            "context.scale", "context.frequency", "status", "symbol");

    /** Status and symbol texts that say nothing about a value. */
    private static final Set<String> PLAIN = Set.of("", "normal", "normale", "none", "aucun");

    /** Labels for the main fields, whose own names are the server's. */
    private static final Map<String, Supplier<String>> NAMES = Map.of(
            "vector_id", () -> Text.of("Vector number", "Numéro de vecteur"),
            "ref_period_span", () -> Text.of("What the period covers", "Ce que couvre la période"),
            "context.series_title", () -> Text.of("Series title", "Titre de la série"),
            "context.geography", () -> Text.of("Geography", "Géographie"),
            "context.unit", () -> Text.of("Unit", "Unité"),
            "context.scale", () -> Text.of("Scale", "Échelle"),
            "context.frequency", () -> Text.of("Frequency", "Fréquence"),
            "status", () -> Text.of("Quality status", "Indicateur de qualité"),
            "symbol", () -> Text.of("Symbol", "Symbole"));

    private static final int MAX_LABEL = 80;

    /** The server's note on a period with two ends, such as July 2025 to June 2026. */
    static final Pattern TWO_ENDS = Pattern.compile("(^| )(Each period has two ends|Chaque période a deux bornes)");

    public List<Map<String, Object>> rows;

    /** Variable labels by field, for the fields whose own name says less. */
    public final Map<String, String> labels = new LinkedHashMap<>();

    /** Full series titles by field, for the ones a label cuts. */
    public final Map<String, String> titles = new LinkedHashMap<>();

    /** The place each series is for, when the source says it. */
    public final Map<String, String> places = new LinkedHashMap<>();

    /** Which series each field holds, and how it was computed: the same in both languages when published. */
    public final Map<String, String> identities = new LinkedHashMap<>();

    /** Fields left out because they are not among the main ones. */
    public final List<String> dropped = new ArrayList<>();

    /** The values that carry a quality flag, for the datasets that have no variable for it. */
    public final List<String> flags = new ArrayList<>();

    /** The frequency every row shares, in the server's words, or "". */
    public final String frequency;

    /** How the values of every row were computed, or "" for published ones. */
    public String computed = "";

    /** Whether the series come in more than one frequency. */
    public boolean mixed = false;

    /** The frequencies that the series say they have. */
    private final Set<String> lengths = new LinkedHashSet<>();

    /** What deflate needs to know of each variable of values (see Basis). */
    public final Map<String, String> basis = new LinkedHashMap<>();

    /** "vector=problem" for series that only their members or table tell apart from current dollars; null when rows cannot say. */
    public List<String> real;

    public Shape(Object payload, List<Map<String, Object>> records, boolean all, boolean wide) {
        this(payload, records, all, wide, new Periods(""));
    }

    Shape(Object payload, List<Map<String, Object>> records, boolean all, boolean wide, Periods periods) {
        rows = records;
        Set<String> fields = fields();
        boolean vectors = fields.containsAll(Arrays.asList("vector_id", "ref_period", "value"))
                && fields.stream().anyMatch(field -> field.startsWith("context."));
        frequency = frequency(payload, vectors);

        // Only now: what is left of the dates would not show the frequency.
        if (!periods.typed.isEmpty()) {
            periods.check(frequency);
            lengths.forEach(periods::check);
            String time = first(TIME, fields);
            rows = rows.stream().filter(row -> periods.keeps(Json.text(row.get(time)))).collect(Collectors.toList());
            if (rows.isEmpty()) {
                throw Periods.none(periods.typed);
            }
        }
        if (vectors) {
            vectorBasis(payload, wide);
            describeVectors();

            // A value withheld for confidentiality (x) has the status "normal": this is its reason.
            for (Map<String, Object> row : rows) {
                Object code = row.get("security_level_code");
                String status = Json.text(row.get("status")).toLowerCase(Locale.ROOT);
                if (code instanceof Long && (Long) code != 0 && PLAIN.contains(status)) {
                    row.put("status", row.getOrDefault("security_level", "suppressed"));
                }
            }
        } else if (fields.containsAll(Arrays.asList("vector_id", "ref_period", "value"))) {

            // Statistics Canada did not say what the series are.
            String unsaid = Basis.write(0, "unit", false, false, "");
            basis.put("value", unsaid);
            rows.forEach(row -> basis.put("v" + Json.text(row.get("vector_id")), unsaid));
        }
        describeNamedSeries(payload);
        namedBasis(payload);
        if (wide) {
            widen();
        } else {
            if (vectors) {
                Map<String, List<String>> flagged = new LinkedHashMap<>();
                rows.forEach(row -> flag(flagged, "v" + Json.text(row.get("vector_id")), row, "ref_period"));
                list(flagged);
            }
            if (!all) {
                keepMain(vectors);
            }
        }
        shorten();
    }

    private Set<String> fields() {
        Set<String> fields = new LinkedHashSet<>();
        rows.forEach(row -> fields.addAll(row.keySet()));
        return fields;
    }

    /** The frequency all the series have; the Bank of Canada leaves out that of some. */
    private String frequency(Object payload, boolean vectors) {
        Set<String> found = new LinkedHashSet<>();
        boolean[] occasional = {false};
        rows.forEach(row -> found.add(canonical(Json.text(row.getOrDefault("context.frequency", row.get("frequency"))),
                occasional)));
        Map<String, Object> named = Json.object(Json.object(payload).get("series"));
        if (found.equals(Set.of(""))) {
            found.clear();
            named.values().forEach(series -> found.add(canonical(Json.text(Json.object(series).get("frequency")), occasional)));
        }
        lengths.addAll(found);
        mixed = found.size() > 1;

        // A yearly and a monthly series of the Bank: the dates count months.
        List<String> units = Arrays.asList("%tm", "%tq", "%th", "%ty");
        if (!named.isEmpty() && mixed && found.stream().allMatch(word -> units.contains(Dates.unit(word)))) {
            String step = seen();
            if (step != null) {
                mixed = false;
                return Stream.concat(found.stream(), Stream.of(step).filter(word -> !word.isEmpty()))
                        .min(Comparator.comparingInt(word -> units.indexOf(Dates.unit(word)))).get();
            }
        }
        String only = found.size() == 1 ? found.iterator().next() : "";
        if (!vectors && named.isEmpty() || !found.contains("") && !(vectors && found.isEmpty())) {
            return only;
        }

        // Some series do not say: their dates do.
        found.remove("");
        if (found.size() > 1) {
            return "";
        }
        String said = found.isEmpty() ? "" : found.iterator().next();
        String seen = seen();
        int coarse = units.indexOf(Dates.unit(said));
        mixed = coarse >= 0 && (seen == null || !seen.isEmpty() && units.indexOf(Dates.unit(seen)) < coarse);

        // One occasional value dated January, such as a survey's: a year.
        if (said.isEmpty() && "".equals(seen) && occasional[0] && january()) {
            return "annual";
        }
        return mixed ? "" : !said.isEmpty() ? said : seen == null ? "" : seen;
    }

    /**
     * A frequency in one word for each length. "Occasional" alone, or by day as for quarterly
     * population, says nothing of the periods: "".
     */
    private static String canonical(String word, boolean[] occasional) {
        switch (Basis.months(word)) {
            case 1:
                return "monthly";
            case 3:
                return "quarterly";
            case 6:
                return "semi-annual";
            case 12:
                return "annual";
            case 0:
                return word.toLowerCase(Locale.ROOT).matches("business daily|quotidienne?") ? "daily" : word;
            default:
                if (word.toLowerCase(Locale.ROOT).startsWith("occasion")) {
                    occasional[0] = true;
                    return "";
                }
                return word;
        }
    }

    private boolean january() {
        String time = first(TIME, fields());
        return rows.stream().allMatch(row -> Json.text(row.get(time)).matches("\\d{4}-01-01"));
    }

    /**
     * The frequency the dates show when all are the first of a month: "" for a single date, and
     * null when some are another day.
     */
    private String seen() {
        String time = first(TIME, fields());
        return steps(rows.stream().map(row -> Json.text(row.get(time))).collect(Collectors.toList()));
    }

    static String steps(Collection<String> dates) {
        Set<Integer> months = new TreeSet<>();
        for (String date : dates) {
            if (date.matches("\\d{4}-\\d{2}-01")) {
                months.add(Integer.parseInt(date.substring(0, 4)) * 12 + Integer.parseInt(date.substring(5, 7)) - 1);
            } else if (!date.isEmpty()) {
                return null;
            }
        }
        if (months.size() < 2) {
            return "";
        }
        int start = months.iterator().next();
        int step = 0;
        for (int month : months) {
            step = BigInteger.valueOf(step).gcd(BigInteger.valueOf(month - start)).intValue();
        }
        return step % 12 == 0 ? "annual" : step % 6 == 0 ? "semi-annual" : step % 3 == 0 ? "quarterly" : "monthly";
    }

    private static String unit(Object unit, Object scale) {
        String size = Json.text(scale);
        boolean plain = size.isEmpty() || size.equalsIgnoreCase("units") || size.equalsIgnoreCase("unités");
        String name = Json.text(unit);
        return plain || name.toLowerCase(Locale.ROOT).endsWith(size.toLowerCase(Locale.ROOT)) ? name : name + ", " + size;
    }

    /** A title and its unit in the 80 characters a variable label holds; the unit stays whole. */
    static String label(String title, String unit) {
        String end = unit.isEmpty() ? "" : " (" + unit + ")";
        int room = Math.max(0, MAX_LABEL - end.length());
        String cut = title.length() <= room ? title : title.substring(0, Math.max(0, room - 3)) + "...";
        String label = cut + end;
        return label.length() <= MAX_LABEL ? label : label.substring(0, MAX_LABEL);
    }

    /**
     * A value label, which append writes to a do-file (label save) and runs: a line break would start a
     * new command there and a double quote could end the label's own quotes.
     */
    public static String seriesLabel(String text) {
        return text.replaceAll("[\\p{Cc}\\u2028\\u2029]+", " ").replace('"', '\'');
    }

    private final Map<String, String> vectorTitles = new LinkedHashMap<>();
    private final Map<String, String> vectorUnits = new LinkedHashMap<>();
    private final Map<String, String> vectorFormulas = new LinkedHashMap<>();
    private final Map<String, String> vectorTransforms = new LinkedHashMap<>();

    /** What a label has in parentheses: the unit, and the transform that made the values. */
    private static String measure(String unit, String transform) {
        return unit + (unit.isEmpty() || transform.isEmpty() ? "" : ", ") + transform;
    }

    /** A series' full title, with its unit and how its values were computed. */
    private static String title(String title, String unit, String formula) {
        return title + (unit.isEmpty() ? "" : " (" + unit + ")") + (formula.isEmpty() ? "" : "; " + formula);
    }

    private void describeVectors() {
        for (Map<String, Object> row : rows) {
            String id = Json.text(row.get("vector_id"));
            vectorTitles.putIfAbsent(id, Json.text(row.get("context.series_title")));
            vectorUnits.putIfAbsent(id, unit(row.get("context.unit"), row.get("context.scale")));
            vectorFormulas.putIfAbsent(id, Json.text(row.get("context.computed")));
            vectorTransforms.putIfAbsent(id, Json.text(row.get("context.transform")));
            row.remove("context.computed");
            row.remove("context.transform");
        }
        Set<String> formulas = new LinkedHashSet<>(vectorFormulas.values());
        computed = String.join("; ", formulas);
        Set<String> units = new LinkedHashSet<>();
        vectorUnits.forEach((id, unit) -> units.add(measure(unit, vectorTransforms.get(id))));
        String shared = units.size() == 1 ? units.iterator().next() : "";
        if (!shared.isEmpty()) {
            labels.put("value", label(Text.of("Value", "Valeur"), shared));
        }
    }

    /** Labels for results with one field per series, such as the Bank of Canada's. */
    private void describeNamedSeries(Object payload) {
        Json.object(Json.object(payload).get("series")).forEach((name, value) -> {
            Map<String, Object> series = Json.object(value);
            String title = Json.text(series.get("label"));
            if (!title.isEmpty()) {
                String unit = Json.text(series.get("unit"));
                labels.put("values." + name, label(title, measure(unit, Json.text(series.get("transform")))));
                titles.put("values." + name, title(title, unit, Json.text(series.get("computed"))));
            }
            identities.put("values." + name, (name + " " + Json.text(series.get("computed"))).trim());
        });
    }

    private void vectorBasis(Object payload, boolean wide) {
        Map<String, String> notes = new LinkedHashMap<>();
        List<Object> series = new ArrayList<>(Json.array(Json.object(payload).get("series")));
        series.add(payload);
        for (Object item : series) {
            Object context = Json.object(item).get("context");
            notes.put(Json.text(Json.object(item).get("vector_id")), Json.array(Json.object(context).get("notes"))
                    .stream().map(Json::text).collect(Collectors.joining(" ")));
        }
        Map<String, List<Map<String, Object>>> vectors = new LinkedHashMap<>();
        rows.forEach(row -> vectors.computeIfAbsent(Json.text(row.get("vector_id")), id -> new ArrayList<>()).add(row));
        Set<Integer> lengths = new LinkedHashSet<>();
        String[] found = {"", ""};
        boolean[] twoEnds = {false};
        List<String> constant = new ArrayList<>();
        real = constant;
        vectors.forEach((id, own) -> {
            Map<String, Object> row = own.get(0);
            String word = Json.text(row.get("context.frequency"));
            int months = Basis.months(word);
            if (months == Basis.UNKNOWN) {
                List<String> dates = own.stream().map(each -> Json.text(each.get("ref_period"))).collect(Collectors.toList());
                String step = steps(dates);
                months = step == null ? 0 : !step.isEmpty() ? Basis.months(step)
                        : dates.get(0).endsWith("-01-01") ? 12 : Basis.UNKNOWN;
            }
            String unit = Json.text(row.get("context.unit"));
            String note = notes.getOrDefault(id, "");
            String transform = Json.text(row.get("context.transform"));
            String problem = transform.contains("pct_change") ? "percent" : transform.equals("index") ? "index"
                    : Basis.problem(unit, Json.text(row.get("context.series_title")), Json.text(row.get("context.table_title")));
            boolean span = TWO_ENDS.matcher(note).find();
            if (wide) {
                basis.put("v" + id, Basis.write(months, problem, span, false, unit));
                places.put("v" + id, Json.text(row.get("context.geography")));
                return;
            }
            if (!problem.isEmpty() && !problem.equals(Basis.problem(unit, "", ""))) {
                constant.add(id + "=" + problem);
            }

            // A change in percent keeps the unit of its level in its rows.
            if (transform.contains("pct_change") || transform.equals("index")) {
                real = null;
            }
            lengths.add(months);
            twoEnds[0] |= span;
            if (found[0].isEmpty() && !problem.isEmpty()) {
                found[0] = problem;
                found[1] = unit;
            }
        });
        if (!wide && !lengths.isEmpty()) {
            int months = lengths.size() == 1 ? lengths.iterator().next() : Basis.MIXED;
            basis.put("value", Basis.write(months, found[0], twoEnds[0], true, found[1]));
        }
    }

    private void namedBasis(Object payload) {
        Json.object(Json.object(payload).get("series")).forEach((name, value) -> {
            Map<String, Object> series = Json.object(value);
            String unit = Json.text(series.get("unit"));
            String transform = Json.text(series.get("transform"));
            String problem = transform.contains("pct_change") ? "percent" : transform.equals("index") ? "index"
                    : Basis.problem(unit, Json.text(series.get("label")), "");
            String word = Json.text(series.get("frequency"));
            basis.put("values." + name, Basis.write(word.isEmpty() ? spacing("values." + name) : Math.max(0, Basis.months(word)),
                    problem, false, false, unit));
        });
    }

    /** The months between the dates that have a value of this field, for a result that gives no frequency. */
    private int spacing(String field) {
        String time = first(TIME, fields());
        List<String> dates = rows.stream().filter(row -> row.get(field) != null)
                .map(row -> Json.text(row.get(time))).collect(Collectors.toList());
        String step = dates.isEmpty() ? null : steps(dates);
        return step == null ? 0 : Basis.months(step);
    }

    /** One line for each Statistics Canada series: its vector, title and unit. */
    public List<String> seriesLines() {
        List<String> lines = new ArrayList<>();
        vectorTitles.forEach((id, title) -> {
            lines.add("v" + id + ": " + title(title, vectorUnits.get(id), ""));
        });
        return lines;
    }

    private void keepMain(boolean vectors) {
        Set<String> fields = fields();
        List<String> kept = new ArrayList<>();
        if (vectors) {
            NAMES.forEach((field, name) -> labels.putIfAbsent(field, name.get()));
            // Most periods have one end, and nothing to say here.
            boolean spans = rows.stream().anyMatch(row -> row.get("ref_period_span") != null);
            MAIN.stream().filter(fields::contains)
                    .filter(field -> spans || !field.equals("ref_period_span")).forEach(kept::add);
        } else {
            for (String field : fields) {
                boolean empty = rows.stream().allMatch(row -> row.get(field) == null);
                if (!(field.equals("non_numeric") && empty)) {
                    kept.add(field);
                }
            }
        }
        for (String field : fields) {
            if (!kept.contains(field)) {
                dropped.add(field);
            }
        }
        List<Map<String, Object>> out = new ArrayList<>();
        for (Map<String, Object> row : rows) {
            Map<String, Object> main = new LinkedHashMap<>();
            kept.stream().filter(row::containsKey).forEach(field -> main.put(field, row.get(field)));
            out.add(main);
        }
        rows = out;
    }

    private static String first(List<String> names, Set<String> fields) {
        return names.stream().filter(fields::contains).findFirst().orElse(null);
    }

    private static void flag(Map<String, List<String>> flagged, String name, Map<String, Object> row, String time) {
        for (String field : Arrays.asList("status", "symbol")) {
            String flag = Json.text(row.get(field));
            if (!PLAIN.contains(flag.toLowerCase(Locale.ROOT))) {
                flagged.computeIfAbsent(name + ": " + flag, key -> new ArrayList<>()).add(Json.text(row.get(time)));
            }
        }
    }

    // Ratings that ask for no care, as in "data quality: very good".
    private static final Pattern GOOD = Pattern.compile("\\b(excellente?|good|bonn?e?|acceptable)$", Pattern.CASE_INSENSITIVE);

    /** The flags that ask for care on a series' published values, for values computed from them. */
    static List<String> cautions(String name, List<Object> published, String time) {
        Map<String, List<String>> flagged = new LinkedHashMap<>();
        published.forEach(row -> flag(flagged, name, Json.object(row), time));
        List<String> out = new ArrayList<>();
        flagged.forEach((flag, dates) -> {
            if (!GOOD.matcher(flag).find()) {
                out.add(flag + " (" + String.join(", ", dates) + ")");
            }
        });
        return out;
    }

    /** The flags, with the good ratings after the ones that ask for care. */
    private void list(Map<String, List<String>> flagged) {
        List<String> good = new ArrayList<>();
        flagged.forEach((flag, dates) ->
                (GOOD.matcher(flag).find() ? good : flags).add(flag + " (" + String.join(", ", dates) + ")"));
        flags.addAll(good);
    }

    /** One row per period and one field per series. */
    private void widen() {
        Set<String> fields = fields();
        String time = first(TIME, fields);
        boolean already = fields.stream().anyMatch(field -> field.startsWith("values."));
        String series = first(SERIES, fields);
        if (time == null || !already && (series == null || !fields.contains("value"))) {
            throw new MapleStatsException(MapleStatsException.SYNTAX, Text.of(
                    "option wide: this result has no series, period and value to spread; use reshape wide",
                    "option wide : ce résultat n'a pas à la fois une série, une période et une valeur à répartir; utilisez reshape wide"));
        }
        TreeMap<String, Map<String, Object>> periods = new TreeMap<>();
        Map<String, List<String>> flagged = new LinkedHashMap<>();
        Set<String> names = new LinkedHashSet<>();
        for (Map<String, Object> row : rows) {
            if (row.get(time) == null) {
                continue;  // A series with no observations.
            }
            Map<String, Object> out = periods.computeIfAbsent(Json.text(row.get(time)), period -> {
                Map<String, Object> fresh = new LinkedHashMap<>();
                fresh.put(time, row.get(time));
                return fresh;
            });
            if (already) {
                row.forEach((field, value) -> {
                    if (field.startsWith("values.")) {
                        out.put(field, value);
                    }
                });
                continue;
            }
            String id = Json.text(row.get(series));
            String name = series.equals("vector_id") ? "v" + id : id;
            names.add(name);
            if (out.containsKey(name)) {
                throw new MapleStatsException(MapleStatsException.SYNTAX, Text.of(
                        "option wide: series " + id + " has more than one value for " + row.get(time)
                                + "; load it without wide",
                        "option wide : la série " + id + " a plus d'une valeur pour " + row.get(time)
                                + "; chargez-la sans wide"));
            }
            out.put(name, row.get("value"));
            flag(flagged, name, row, time);
        }
        list(flagged);
        if (!already) {
            fields.stream().filter(field -> !Arrays.asList(series, time, "value").contains(field)).forEach(dropped::add);
        }
        rows = new ArrayList<>(periods.values());
        labelWide();
    }

    /** Each vector's label is what sets its title apart from the others'. */
    private void labelWide() {
        List<String[]> parts = new ArrayList<>();
        vectorTitles.values().forEach(title -> parts.add(title.split(";")));
        vectorTitles.forEach((id, title) -> {
            String[] own = title.split(";");
            List<String> distinct = new ArrayList<>();
            for (int i = 0; i < own.length; i++) {
                int at = i;
                if (parts.stream().anyMatch(p -> p.length != own.length || !p[at].equals(own[at]))) {
                    distinct.add(own[i]);
                }
            }
            String unit = vectorUnits.get(id);
            labels.put("v" + id, label(distinct.isEmpty() ? title : String.join("; ", distinct),
                    measure(unit, vectorTransforms.get(id))));
            titles.put("v" + id, title(title, unit, vectorFormulas.get(id)));
            identities.put("v" + id, ("v" + id + " " + Json.text(vectorFormulas.get(id))).trim());
        });
    }

    /** "context.unit" as "unit", unless another field has that name. */
    private void shorten() {
        Set<String> fields = fields();
        Map<String, String> names = new LinkedHashMap<>();
        Set<String> taken = new LinkedHashSet<>();
        for (String field : fields) {
            taken.add(field.toLowerCase(Locale.ROOT));
        }
        for (String field : fields) {
            String brief = field.replaceFirst("^(context|values)\\.", "");
            boolean free = !brief.isEmpty() && !brief.equals(field) && taken.add(brief.toLowerCase(Locale.ROOT));
            names.put(field, free ? brief : field);
        }
        List<Map<String, Object>> out = new ArrayList<>();
        for (Map<String, Object> row : rows) {
            Map<String, Object> renamed = new LinkedHashMap<>();
            row.forEach((field, value) -> renamed.put(names.get(field), value));
            out.add(renamed);
        }
        rows = out;
        names.forEach((field, name) -> {
            if (!field.equals(name)) {
                String label = labels.remove(field);
                labels.put(name, label == null ? field : label);
                String known = basis.remove(field);
                if (known != null) {
                    basis.put(name, known);
                }
                String identity = identities.remove(field);
                if (identity != null) {
                    identities.put(name, identity);
                }
                String title = titles.remove(field);
                if (title != null) {
                    titles.put(name, title);
                }
            }
        });
    }
}
