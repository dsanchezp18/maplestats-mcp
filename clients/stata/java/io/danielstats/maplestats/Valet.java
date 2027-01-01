package io.danielstats.maplestats;

import java.net.http.HttpResponse;
import java.time.DateTimeException;
import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.TreeMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

/**
 * The Bank of Canada's Valet service, read straight from the Bank, by the rules of the MapleStats
 * server's modules/boc. The Bank answers in French on its French address only.
 */
final class Valet {
    private static final String BASE = "https://www.bankofcanada.ca/valet/";
    private static final String BASE_FR = "https://www.banqueducanada.ca/valet/";
    private static final int MOST_BYTES = 200_000;
    private static final int DATES_WITHOUT_WINDOW = 30;
    private static final List<String> RECENT = List.of("recent", "recent_weeks", "recent_months", "recent_years");

    private static final Map<String, Integer> PER_YEAR =
            Map.of("monthly", 12, "mensuel", 12, "quarterly", 4, "trimestriel", 4, "annual", 1, "annuel", 1);
    private static final Pattern RATE_WORDS = Pattern.compile(
            "percent|pourcent|\\byields?\\b|rendement|interest rate|taux d.int[ée]r[êe]t|policy rate|taux directeur|prime rate|"
                    + "taux pr[ée]f[ée]rentiel|bank rate|taux officiel",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);

    // Days without a new value after which a series has ended, by the word for its frequency.
    private static final Map<String, Integer> STALE_AFTER = staleAfter();

    private static final Pattern NOON = Pattern.compile("^([A-Z]{3})_(NOON|CLOSE)$");
    private static final Pattern NOON_MONTHLY = Pattern.compile("^IEXM\\d{4}(?:_AVG)?$");
    private static final Pattern NOON_ANNUAL = Pattern.compile("^STATIC_XAVG_A_(IEXE\\d{4})$");
    private static final Pattern NOT_SPOT =
            Pattern.compile("\\d+.?(?:day|jour)|forward|à terme|month|mois", Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);
    private static final Map<String, String> SUCCESSORS = Map.of("IEXE0101_RECIPROCAL", "FXCADUSD");
    private static final Pattern RATE = Pattern.compile("^FX([AM]?)([A-Z]{3})([A-Z]{3})$");

    private final Publisher publisher;
    private final Direct direct;
    private final Words w;

    Valet(Publisher publisher, Direct direct, Words w) {
        this.publisher = publisher;
        this.direct = direct;
        this.w = w;
    }

    private static Map<String, Integer> staleAfter() {
        Map<String, Integer> out = new LinkedHashMap<>();
        for (String entry : ("daily 90,quotidien 90,weekly 120,hebdomadaire 120,monthly 400,mensuel 400,quarterly 730,"
                + "trimestriel 730,annual 1461,annuel 1461,yearly 1461").split(",")) {
            out.put(entry.split(" ")[0], Integer.valueOf(entry.split(" ")[1]));
        }
        return out;
    }

    // Requests ----------------------------------------------------------------------------

    private String address(String path, Map<String, Object> parameters) {
        return (w.french ? BASE_FR : BASE) + path + Publisher.query(parameters);
    }

    private Map<String, Object> ask(String path, Map<String, Object> parameters) {
        HttpResponse<byte[]> response = publisher.send(address(path, parameters), null, null, w);
        int status = response.statusCode();
        if (status == 200) {
            return Json.object(publisher.json(response, path, w));
        }
        String said = "";
        try {
            said = Json.text(Json.object(publisher.json(response, path, w)).get("message"));
        } catch (MapleStatsException notJson) {
            said = "";
        }
        if (status == 404) {
            throw w.typed(Words.NOT_FOUND, said.isEmpty() ? path + ": not found." : said,
                    said.isEmpty() ? path + " : introuvable." : said);
        }
        if (status == 400) {
            throw w.typed(Words.INVALID, said.isEmpty() ? path + ": rejected the request (HTTP 400)." : said,
                    said.isEmpty() ? path + " : requête refusée (HTTP 400)." : said);
        }
        throw w.typed(Words.BAD_ANSWER, path + ": upstream returned HTTP " + status + ": " + said,
                path + " : la source a renvoyé le code HTTP " + status + " : " + said);
    }

    private static String path(List<String> names) {
        return "observations/" + names.stream().map(Publisher::encode).collect(Collectors.joining(",")) + "/json";
    }

    private Map<String, Object> read(String path, Map<String, Object> parameters) {
        return publisher.kept(address(path, parameters), () -> ask(path, parameters));
    }

    /** The newest row of each series, or null when the Bank does not give it: it only serves a note. */
    private List<Map<String, Object>> newest(String path) {
        try {
            return rows(read(path, Client.map("recent", 1L)), path);
        } catch (MapleStatsException error) {
            if (error.rc == MapleStatsException.BREAK) {
                throw error;
            }
            return null;
        }
    }

    private MapleStatsException unreadable(String path, String field) {
        String name = Words.quote(field);
        return w.typed(Words.BAD_ANSWER,
                path + ": the Valet response has no usable " + name + " field; its payload may have changed.",
                path + " : la réponse de Valet n'a pas de champ " + name + " utilisable ; son format a peut-être changé.");
    }

    private String name(Object typed, String en, String fr) {
        String name = Json.text(typed).trim();
        if (name.isEmpty()) {
            throw w.typed(Words.INVALID, en + " name must not be empty.", fr + " ne doit pas être vide.");
        }
        return name;
    }

    private Map<String, Object> window(Map<String, Object> arguments) {
        Map<String, Object> out = new LinkedHashMap<>();
        for (String name : List.of("start_date", "end_date")) {
            if (arguments.get(name) != null) {
                out.put(name, arguments.get(name));
            }
        }
        boolean range = !out.isEmpty();
        for (String name : RECENT) {
            if (arguments.get(name) != null) {
                out.put(name, arguments.get(name));
            }
        }
        if (range && RECENT.stream().anyMatch(out::containsKey)) {
            throw w.typed(Words.INVALID,
                    "Cannot mix start_date/end_date with recent/recent_weeks/recent_months/recent_years.",
                    "start_date/end_date ne peuvent pas être combinés avec recent/recent_weeks/recent_months/recent_years.");
        }
        return out;
    }

    // Rows --------------------------------------------------------------------------------

    private static LocalDate date(Map<String, Object> row) {
        return LocalDate.parse(Json.text(row.get("ref_date")));
    }

    private static Map<String, Object> values(Map<String, Object> row) {
        return Json.object(row.get("values"));
    }

    private static Double number(String text) {
        try {
            double value = Double.parseDouble(text.trim());
            return Double.isNaN(value) || Double.isInfinite(value) ? null : Double.valueOf(value);
        } catch (NumberFormatException error) {
            return null;
        }
    }

    private List<Map<String, Object>> rows(Map<String, Object> answer, String path) {
        List<Map<String, Object>> out = new ArrayList<>();
        for (Map<String, Object> row : SeriesNotes.objects(answer.get("observations"))) {
            if (!row.containsKey("d")) {
                throw unreadable(path, "d");
            }
            Map<String, Object> values = new LinkedHashMap<>();
            Map<String, Object> texts = new LinkedHashMap<>();
            row.forEach((code, entry) -> {
                if (code.equals("d") || !(entry instanceof Map)) {
                    return;
                }
                String raw = Json.text(Json.object(entry).get("v"));
                values.put(code, number(raw));
                if (values.get(code) == null && !raw.trim().isEmpty()) {
                    texts.put(code, raw);
                }
            });
            out.add(Client.map("ref_date", row.get("d"), "values", values, "non_numeric", texts.isEmpty() ? null : texts));
        }
        return out;
    }

    private static List<LocalDate> dates(List<Map<String, Object>> rows, String code) {
        return rows.stream().filter(row -> values(row).containsKey(code)).map(Valet::date).collect(Collectors.toList());
    }

    private static List<Transform.Point> points(List<Map<String, Object>> rows, String code) {
        return rows.stream().filter(row -> values(row).containsKey(code))
                .map(row -> new Transform.Point(date(row), (Double) values(row).get(code))).collect(Collectors.toList());
    }

    private static LocalDate last(List<LocalDate> dates) {
        return dates.isEmpty() ? null : Collections.max(dates);
    }

    /** Characters of a row as JSON without blanks, plus the comma after it. */
    private static int size(Map<String, Object> row) {
        int pairs = values(row).size() + Json.object(row.get("non_numeric")).size();
        int lists = row.get("non_numeric") == null ? 1 : 2;
        return Json.write(row).length() - 5 - (2 * pairs - lists) + 1;
    }

    /** The newest rows that fit, in the Bank's order, and only 30 when no window was asked for. */
    private static List<Map<String, Object>> keepLatest(List<Map<String, Object>> rows, boolean noWindow) {
        if (rows.isEmpty()) {
            return rows;
        }
        List<Map<String, Object>> newestFirst = new ArrayList<>(rows);
        boolean turned = !date(rows.get(0)).isAfter(date(rows.get(rows.size() - 1)));
        if (turned) {
            Collections.reverse(newestFirst);
        }
        List<Map<String, Object>> kept = new ArrayList<>();
        int used = 0;
        for (Map<String, Object> row : newestFirst) {
            used += size(row);
            if (!kept.isEmpty() && used > MOST_BYTES || noWindow && kept.size() == DATES_WITHOUT_WINDOW) {
                break;
            }
            kept.add(row);
        }
        if (turned) {
            Collections.reverse(kept);
        }
        return kept;
    }

    private String cutNote(int kept, int all) {
        return kept >= all ? null : w.say(
                "Returned the most recent " + w.count(kept) + " of " + w.count(all) + " observation dates; pass"
                        + " start_date/end_date or recent_* to choose the window.",
                "Seules les " + w.count(kept) + " dates d'observation les plus récentes sur " + w.count(all)
                        + " sont renvoyées ; passez start_date/end_date ou recent_* pour choisir la période.");
    }

    private String textNote(List<Map<String, Object>> rows) {
        int count = rows.stream().mapToInt(row -> Json.object(row.get("non_numeric")).size()).sum();
        return count == 0 ? null : w.say(
                count + " value(s) Valet sent as text that is not a number are null in `values`; the text as sent is in the"
                        + " row's `non_numeric`.",
                count + " valeur(s) envoyée(s) par Valet sous forme de texte non numérique sont nulles dans `values` ; le"
                        + " texte reçu est dans `non_numeric` de la ligne.");
    }

    // Series ------------------------------------------------------------------------------

    private static String frequency(Map<String, Object> detail) {
        String frequency = Json.text(Json.object(detail.get("metadata")).get("frequency"));
        return frequency.isEmpty() ? Json.text(detail.get("dateFormat")) : frequency;
    }

    private static Boolean stale(LocalDate latest, String frequency) {
        Integer most = STALE_AFTER.entrySet().stream()
                .filter(entry -> frequency.toLowerCase(Locale.ROOT).contains(entry.getKey()))
                .map(Map.Entry::getValue).findFirst().orElse(null);
        return latest == null || most == null ? null
                : Boolean.valueOf(ChronoUnit.DAYS.between(latest, LocalDate.now(Wds.EASTERN)) > most);
    }

    /** A noon or closing exchange rate, or an average of one, which ended in April 2017. */
    private static boolean noon(String name, String label) {
        return SUCCESSORS.containsKey(name) || NOON.matcher(label).matches() || NOON_ANNUAL.matcher(label).matches()
                || NOON_MONTHLY.matcher(name).matches() && label.matches("[A-Z]{3}");
    }

    /** The labels of all the Bank's series, or null when it does not give them. */
    private Map<String, Object> inventory() {
        try {
            return Json.object(read("lists/series/json", Map.of()).get("series"));
        } catch (MapleStatsException error) {
            if (error.rc == MapleStatsException.BREAK) {
                throw error;
            }
            return null;
        }
    }

    private static String successor(String name, String label, String description, Map<String, Object> inventory) {
        String candidate = null;
        Matcher noon = NOON.matcher(label);
        Matcher annual = NOON_ANNUAL.matcher(label);
        if (SUCCESSORS.containsKey(name)) {
            candidate = SUCCESSORS.get(name);
        } else if (!noon(name, label) || NOT_SPOT.matcher(description).find()) {
            return null;
        } else if (noon.matches()) {
            candidate = "FX" + noon.group(1) + "CAD";
        } else if (NOON_MONTHLY.matcher(name).matches()) {
            candidate = "FXM" + label + "CAD";
        } else if (annual.matches() && inventory != null) {
            Matcher daily = NOON.matcher(Json.text(Json.object(inventory.get(annual.group(1))).get("label")));
            candidate = daily.matches() ? "FXA" + daily.group(1) + "CAD" : null;
        }
        return candidate != null && inventory != null && !inventory.containsKey(candidate) ? null : candidate;
    }

    private String endedNote(boolean noon, LocalDate latest, String frequency, String successor) {
        String by = successor == null ? "." : w.french ? " ; série qui la remplace : " + successor + "."
                : "; successor: " + successor + ".";
        if (noon) {
            return w.say(
                    "Discontinued: last observation " + latest + ". The Bank stopped publishing noon and closing exchange rates"
                            + " after 2017-04-28 and has since published one indicative daily average rate per currency"
                            + (successor == null ? " (none for this series)." : by),
                    "Série abandonnée : dernière observation le " + latest + ". La Banque a cessé de publier ses taux de change"
                            + " à midi et de clôture après le 28 avril 2017 et publie depuis un seul taux moyen quotidien"
                            + " indicatif par devise" + by);
        }
        return w.say(
                "Discontinued: no observation since " + latest + ", far longer than its " + frequency.toLowerCase(Locale.ROOT)
                        + " frequency allows. Valet keeps it for its history, but it is no longer updated" + by,
                "Série abandonnée : aucune observation depuis le " + latest + ", bien plus longtemps que sa fréquence ("
                        + frequency + ") ne le laisse attendre. Valet la conserve pour son historique, mais elle n'est plus mise"
                        + " à jour" + by);
    }

    /** What the Bank says of each series, and whether it still publishes it. */
    private Map<String, Object> described(Map<String, Object> details, List<Map<String, Object>> rows, String path,
            LocalDate end, boolean badEnd) {
        Map<String, LocalDate> latest = new LinkedHashMap<>();
        if (!badEnd && (end == null || !end.isBefore(LocalDate.now(Wds.EASTERN)))) {
            details.keySet().forEach(code -> latest.put(code, last(dates(rows, code))));
            latest.values().removeIf(Objects::isNull);
        }
        boolean unknown = !latest.keySet().containsAll(details.keySet());
        List<Map<String, Object>> newest = unknown ? newest(path) : null;
        if (newest != null) {
            details.keySet().forEach(code -> latest.putIfAbsent(code, last(dates(newest, code))));
        }
        Map<String, Object> out = new LinkedHashMap<>();
        details.forEach((code, one) -> {
            Map<String, Object> detail = Json.object(one);
            String label = Json.text(detail.get("label"));
            String description = Json.text(detail.get("description"));
            Map<String, Object> metadata = Json.object(detail.get("metadata"));
            LocalDate day = latest.get(code);
            String frequency = latest.containsKey(code) ? frequency(detail) : "";
            Boolean stale = stale(day, frequency);
            String successor = null;
            String note = null;
            if (Boolean.TRUE.equals(stale)) {
                boolean noon = noon(code, label.trim());
                successor = noon ? successor(code, label.trim(), description, inventory()) : null;
                note = endedNote(noon, day, frequency, successor);
            }
            out.put(code, Client.map("name", code, "label", label, "description", description,
                    "unit", nullable(metadata.get("unit")), "frequency", nullable(metadata.get("frequency")),
                    "status", stale == null ? null : stale ? "discontinued" : "active",
                    "last_observation", day == null ? null : day.toString(), "successor", successor, "note", note));
        });
        return out;
    }

    private static String nullable(Object value) {
        String text = Json.text(value);
        return text.isEmpty() ? null : text;
    }

    // Exchange rates ------------------------------------------------------------------------

    private String indicative(String code) {
        Matcher rate = RATE.matcher(code);
        if (!rate.matches()) {
            return null;
        }
        return rate.group(1).isEmpty() ? w.say(
                "Indicative rate: one Bank of Canada daily average per currency, published by about 16:30 ET each business day."
                        + " It is not a transactional rate; banks and dealers trade at their own rates.",
                "Taux indicatif : une moyenne quotidienne par devise, publiée par la Banque du Canada vers 16 h 30 (heure de"
                        + " l'Est) chaque jour ouvrable. Ce n'est pas un taux de transaction ; les banques et les courtiers"
                        + " appliquent leurs propres taux.")
                : w.say(
                        "Average of the Bank of Canada's indicative daily average rates (each published by about 16:30 ET); not"
                                + " a transactional rate.",
                        "Moyenne des taux moyens quotidiens indicatifs de la Banque du Canada (chacun publié vers 16 h 30,"
                                + " heure de l'Est) ; ce n'est pas un taux de transaction.");
    }

    /** Whether a rate has the Canadian dollar on one side only. */
    private static boolean canadian(String code) {
        Matcher rate = RATE.matcher(code);
        return rate.matches() && rate.group(2).equals("CAD") != rate.group(3).equals("CAD");
    }

    /** Which way to read an exchange rate, and how the Canadian dollar moved over the rows. */
    private String direction(String code, List<Map<String, Object>> rows) {
        Matcher rate = RATE.matcher(code);
        rate.matches();
        boolean perUnit = rate.group(3).equals("CAD");
        String other = perUnit ? rate.group(2) : rate.group(3);
        String reading = perUnit ? w.say(
                code + " is Canadian dollars per " + other + ": a lower value means a stronger Canadian dollar against " + other
                        + ".",
                code + " est en dollars canadiens par " + other + " : plus la valeur est basse, plus le dollar canadien est fort"
                        + " face à cette devise.")
                : w.say(
                        code + " is " + other + " per Canadian dollar: a higher value means a stronger Canadian dollar against "
                                + other + ".",
                        code + " est en " + other + " par dollar canadien : plus la valeur est haute, plus le dollar canadien"
                                + " est fort face à cette devise.");
        TreeMap<LocalDate, Double> known = new TreeMap<>();
        points(rows, code).stream().filter(point -> point.value != null).forEach(point -> known.put(point.day, point.value));
        if (known.size() < 2) {
            return reading;
        }
        LocalDate start = known.firstKey();
        LocalDate end = known.lastKey();
        double first = known.get(start);
        double last = known.get(end);
        String a = w.shortNumber(first);
        String b = w.shortNumber(last);
        int moved = Double.compare(last, first);
        if (moved == 0) {
            return reading + w.say(" It was " + a + " on both " + start + " and " + end + ": no change.",
                    " Elle était de " + a + " le " + start + " comme le " + end + " : sans changement.");
        }
        boolean stronger = perUnit == moved < 0;
        return reading + w.say(
                " From " + start + " (" + a + ") to " + end + " (" + b + ") it " + (moved < 0 ? "fell" : "rose")
                        + ": the Canadian dollar " + (stronger ? "strengthened" : "weakened") + " against " + other + ".",
                " Du " + start + " (" + a + ") au " + end + " (" + b + "), elle " + (moved < 0 ? "a baissé" : "a augmenté")
                        + " : le dollar canadien " + (stronger ? "s'est raffermi" : "s'est affaibli") + " face à " + other
                        + ".");
    }

    private List<Object> rateNotes(Set<String> codes, List<Map<String, Object>> rows) {
        Set<Object> notes = new LinkedHashSet<>();
        codes.stream().map(this::indicative).filter(Objects::nonNull).forEach(notes::add);
        List<String> rates = codes.stream().filter(Valet::canadian).collect(Collectors.toList());
        if (rates.size() > 3) {
            notes.add(w.say(
                    "Reading Bank of Canada exchange rates: FX{ccy}CAD is Canadian dollars per unit of the other currency, so a"
                            + " lower value means a stronger Canadian dollar; FXCAD{ccy} is the other currency per Canadian"
                            + " dollar, so a higher value means a stronger Canadian dollar.",
                    "Lecture des taux de change de la Banque du Canada : FX{ccy}CAD est en dollars canadiens par unité de"
                            + " l'autre devise, donc une valeur plus basse signifie un dollar canadien plus fort; FXCAD{ccy}"
                            + " est en unités de l'autre devise par dollar canadien, donc une valeur plus haute signifie un"
                            + " dollar canadien plus fort."));
        } else {
            rates.forEach(code -> notes.add(direction(code, rows)));
        }
        return new ArrayList<>(notes);
    }

    // Computed values -------------------------------------------------------------------------

    private static Integer perYear(Map<String, Object> details, String code, List<LocalDate> days) {
        String word = Json.text(Json.object(details.get(code)).get("dateFormat")).trim().toLowerCase(Locale.ROOT);
        return word.isEmpty() ? Transform.spacing(days) : PER_YEAR.get(word);
    }

    /** The window of a request that reaches back far enough for the first change or the index base. */
    private Map<String, Object> historyWindow(List<Map<String, Object>> kept, List<Integer> perYear, Transform request) {
        List<LocalDate> days = kept.stream().map(Valet::date).collect(Collectors.toList());
        int months = 0;
        for (Integer source : perYear) {
            Integer out = request.outPerYear(source);
            months = Math.max(months, request.extraMonths(out == null ? Integer.valueOf(1) : out));
        }
        LocalDate start = Collections.min(days);
        start = months == 0 ? start : Transform.shift(start, -months);
        LocalDate base = request.baseStart();
        return Client.map("start_date", (base != null && base.isBefore(start) ? base : start).toString(),
                "end_date", Collections.max(days).toString());
    }

    private String computedNote(String fetched) {
        return w.say(
                "`transformed` is computed by MapleStats from the published values (see its formula)"
                        + (fetched == null ? "" : "; the history for the lag came from " + fetched)
                        + ". `observations` stay as published.",
                "`transformed` est calculé par MapleStats à partir des valeurs publiées (voir sa formula)"
                        + (fetched == null ? "" : " ; l'historique du décalage vient de " + fetched)
                        + ". `observations` restent telles que publiées.");
    }

    // Tools ------------------------------------------------------------------------------------

    private Map<String, Object> provenance(String path, Map<String, Object> parameters, String schema,
            List<Map<String, Object>> rows, List<Map<String, Object>> kept, LocalDate end, String coverage,
            Set<String> codes) {
        String newer = null;
        if (end != null && end.isBefore(LocalDate.now(Wds.EASTERN))) {
            List<Map<String, Object>> newest = newest(path);
            newer = newest == null ? null : Direct.newerNote(end,
                    last(newest.stream().map(Valet::date).collect(Collectors.toList())),
                    w.french ? "recent, recent_months ou recent_years" : "recent, recent_months or recent_years", "", w);
        }

        // from() without to() asks up to 2199: the address to cite gives the same rows without it.
        Map<String, Object> cited = new LinkedHashMap<>(parameters);
        cited.remove("end_date", "2199-12-31");
        Map<String, Object> out = direct.provenance("boc", address(path, cited), schema, null, coverage,
                Words.join(newer, cutNote(kept.size(), rows.size())), w);
        LocalDate latest = last(rows.stream().map(Valet::date).collect(Collectors.toList()));
        out.put("as_of", latest == null ? null : latest + "T00:00:00Z");
        out.put("caveats", rateNotes(codes, kept));
        return out;
    }

    private static LocalDate end(Map<String, Object> parameters) {
        try {
            return parameters.get("end_date") == null ? null : LocalDate.parse(Json.text(parameters.get("end_date")));
        } catch (DateTimeException error) {
            return null;
        }
    }

    /** boc_get_observations */
    Map<String, Object> observations(Map<String, Object> arguments) {
        List<Object> typed = Json.array(arguments.get("series_names"));
        if (typed.isEmpty()) {
            throw w.typed(Words.INVALID, "series_names must contain at least one series name.",
                    "series_names doit contenir au moins un nom de série.");
        }
        List<String> names = typed.stream().map(one -> name(one, "Series", "Le nom de la série")).collect(Collectors.toList());
        Transform request = new Transform(arguments);
        request.check(w);
        Map<String, Object> parameters = window(arguments);
        String path = path(names);
        Map<String, Object> answer = read(path, parameters);
        Map<String, Object> details = Json.object(answer.get("seriesDetail"));
        List<Map<String, Object>> rows = rows(answer, path);
        List<Map<String, Object>> kept = keepLatest(rows, parameters.isEmpty());

        Map<String, Object> computed = null;
        List<String> coverage = new ArrayList<>(Arrays.asList(textNote(kept)));
        if (request.active()) {
            List<String> codes = details.keySet().stream()
                    .filter(code -> kept.stream().anyMatch(row -> values(row).containsKey(code))).collect(Collectors.toList());
            codes = codes.isEmpty() ? new ArrayList<>(details.keySet()) : codes;
            List<Map<String, Object>> history = rows;
            String fetched = null;
            if (!parameters.isEmpty() && !kept.isEmpty()) {
                List<Integer> perYear = new ArrayList<>();
                codes.forEach(code -> perYear.add(perYear(details, code, dates(rows, code))));
                Map<String, Object> longer = historyWindow(kept, perYear, request);
                history = rows(read(path, longer), path);
                fetched = address(path, longer);
            }
            computed = new LinkedHashMap<>();
            for (String code : codes) {
                Map<String, Object> detail = Json.object(details.get(code));
                String unit = Json.text(Json.object(detail.get("metadata")).get("unit"));
                String title = Json.text(detail.get("label")) + " " + Json.text(detail.get("description"));
                boolean rate = unit.isEmpty() ? RATE_WORDS.matcher(title).find() : Transform.rateUnit(unit, "");
                List<LocalDate> days = dates(kept, code);
                computed.put(code, request.compute(points(history, code), perYear(details, code, dates(history, code)), rate,
                        unit, "", days.isEmpty() ? null : Collections.min(days), last(days), null, w));
            }
            coverage.add(computedNote(fetched));
        }
        LocalDate end = end(parameters);
        Map<String, Object> series = described(details, rows, path, end, end == null && parameters.containsKey("end_date"));
        String covered = coverage.stream().filter(Objects::nonNull).collect(Collectors.joining(" "));
        return Client.map("series", series, "observations", new ArrayList<Object>(kept), "transformed", computed,
                "provenance", provenance(path, parameters, "boc.ObservationsResult", rows, kept, end,
                        covered.isEmpty() ? null : covered, series.keySet()));
    }

    /** boc_get_group_observations */
    Map<String, Object> group(Map<String, Object> arguments) {
        String name = name(arguments.get("group_name"), "Group", "Le nom du groupe");
        Map<String, Object> parameters = window(arguments);
        String path = "observations/group/" + Publisher.encode(name) + "/json";
        Map<String, Object> answer = read(path, parameters);
        Map<String, Object> detail = Json.object(answer.get("groupDetail"));
        List<Map<String, Object>> rows = rows(answer, path);
        List<Map<String, Object>> kept = keepLatest(rows, parameters.isEmpty());
        LocalDate end = end(parameters);
        Map<String, Object> series = described(Json.object(answer.get("seriesDetail")), rows, path, end,
                end == null && parameters.containsKey("end_date"));
        return Client.map(
                "group", Client.map("name", name, "label", Json.text(detail.get("label")),
                        "description", Json.text(detail.get("description")), "link", detail.get("link")),
                "series", series,
                "observations", new ArrayList<Object>(kept),
                "provenance", provenance(path, parameters, "boc.GroupObservationsResult", rows, kept, end, textNote(kept),
                        series.keySet()));
    }
}
