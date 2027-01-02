package io.danielstats.maplestats;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.DayOfWeek;
import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.time.temporal.IsoFields;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;
import java.util.function.DoublePredicate;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

/**
 * Changes, growth rates, indexes, moving averages and aggregates of a published series: the same
 * rules, formulas and notes as the MapleStats server's shared/transform.py. Lags are calendar
 * periods found by date, a missing level gives a missing result, and a percentage changes in points.
 */
final class Transform {
    private static final List<String> SMOOTHABLE =
            List.of("diff", "pct_change", "yoy_diff", "yoy_pct_change", "annualized_pct_change");
    private static final List<String> PERCENT_CHANGES = List.of("pct_change", "yoy_pct_change", "annualized_pct_change");
    private static final int MAX_WINDOW = 120;
    private static final int EDGE_DAYS = 4;

    static final Map<String, Integer> PER_YEAR = Map.of("monthly", 12, "quarterly", 4, "annual", 1);
    private static final Map<Integer, String[]> FREQUENCIES = Map.of(
            12, new String[] {"monthly", "mensuelle"},
            6, new String[] {"bimonthly", "aux deux mois"},
            4, new String[] {"quarterly", "trimestrielle"},
            2, new String[] {"semi-annual", "semestrielle"},
            1, new String[] {"annual", "annuelle"});
    private static final Map<Integer, String[]> PERIODS = Map.of(
            12, new String[] {"months", "mois"},
            6, new String[] {"two-month periods", "périodes de deux mois"},
            4, new String[] {"quarters", "trimestres"},
            2, new String[] {"half-years", "semestres"},
            1, new String[] {"years", "années"});

    /** One value of a series: null when missing. */
    static final class Point {
        final LocalDate day;
        final Double value;

        Point(LocalDate day, Double value) {
            this.day = day;
            this.value = value;
        }
    }

    final String transform;
    final String frequency;
    final String aggregation;
    final String indexBase;
    final Integer window;

    Transform(Map<String, Object> arguments) {
        this.transform = Json.text(arguments.getOrDefault("transform", "level"));
        this.frequency = Json.text(arguments.get("frequency"));
        this.aggregation = Json.text(arguments.getOrDefault("aggregation", "average"));
        this.indexBase = Json.text(arguments.get("index_base"));
        Object span = arguments.get("window");
        this.window = span instanceof Number ? Integer.valueOf(((Number) span).intValue()) : null;
    }

    boolean active() {
        return !transform.equals("level") || !frequency.isEmpty() || !indexBase.isEmpty() || window != null;
    }

    private boolean smooths(String applied) {
        return window != null && SMOOTHABLE.contains(applied);
    }

    void check(Words w) {
        boolean inside = window != null && window >= 2 && window <= MAX_WINDOW;
        if (transform.equals("moving_average")) {
            if (!inside) {
                throw w.typed(Words.INVALID,
                        "transform='moving_average' needs window, the number of periods averaged, from 2 to " + MAX_WINDOW
                                + " (e.g. window=3 with frequency='annual' for a 3-year moving average).",
                        "transform='moving_average' exige window, le nombre de périodes de la moyenne, de 2 à " + MAX_WINDOW
                                + " (p. ex. window=3 avec frequency='annual' pour une moyenne mobile sur 3 ans).");
            }
        } else if (window == null) {
            return;
        } else if (transform.equals("index")) {
            throw w.typed(Words.INVALID,
                    "window does not apply to transform='index': averaging the index and indexing the average give different"
                            + " values (100 falls on a different base), so MapleStats does not pick one. Use"
                            + " transform='moving_average' with window for the smoothed levels.",
                    "window ne s'applique pas à transform='index' : la moyenne mobile de l'indice et l'indice de la moyenne"
                            + " mobile diffèrent (la base 100 n'est pas la même), et MapleStats ne choisit pas à votre place."
                            + " Utilisez transform='moving_average' avec window pour les niveaux lissés.");
        } else if (!SMOOTHABLE.contains(transform)) {
            throw w.typed(Words.INVALID,
                    "window applies to transform='moving_average' (average of the levels) or to a change (diff, pct_change,"
                            + " yoy_diff, yoy_pct_change, annualized_pct_change), which it averages.",
                    "window s'applique à transform='moving_average' (moyenne des niveaux) ou à une variation (diff,"
                            + " pct_change, yoy_diff, yoy_pct_change, annualized_pct_change), dont il fait la moyenne.");
        } else if (!inside) {
            throw w.typed(Words.INVALID,
                    "window, the number of periods averaged, must be from 2 to " + MAX_WINDOW + " (e.g."
                            + " transform='yoy_pct_change', frequency='annual', window=3 for the 3-year moving average of"
                            + " yearly inflation).",
                    "window, le nombre de périodes de la moyenne, doit aller de 2 à " + MAX_WINDOW + " (p. ex."
                            + " transform='yoy_pct_change', frequency='annual', window=3 pour la moyenne mobile sur 3 ans"
                            + " de l'inflation annuelle).");
        }
    }

    // Periods -------------------------------------------------------------------

    private static final Pattern PERIOD =
            Pattern.compile("^(\\d{4})(?:-(?:(\\d{2})(?:-(\\d{2}))?|([QSW])(\\d{1,2})))?$");

    /** A period as its first day and its periods per year (0 for a day or a week); null for anything else. */
    private static Map.Entry<LocalDate, Integer> period(String text) {
        Matcher parts = PERIOD.matcher(text.trim());
        if (!parts.matches()) {
            return null;
        }
        int year = Integer.parseInt(parts.group(1));
        try {
            if (parts.group(3) != null) {
                return Map.entry(LocalDate.parse(parts.group()), 0);
            }
            if (parts.group(2) != null) {
                return Map.entry(LocalDate.of(year, Integer.parseInt(parts.group(2)), 1), 12);
            }
            if (parts.group(4) == null) {
                return Map.entry(LocalDate.of(year, 1, 1), 1);
            }
            int number = Integer.parseInt(parts.group(5));
            switch (parts.group(4)) {
                case "Q":
                    return number < 1 || number > 4 ? null : Map.entry(LocalDate.of(year, 3 * number - 2, 1), 4);
                case "S":
                    return number < 1 || number > 2 ? null : Map.entry(LocalDate.of(year, 6 * number - 5, 1), 2);
                default:
                    return Map.entry(LocalDate.of(year, 1, 4).with(IsoFields.WEEK_OF_WEEK_BASED_YEAR, number)
                            .with(DayOfWeek.MONDAY), 0);
            }
        } catch (java.time.DateTimeException error) {
            return null;
        }
    }

    /** The first day of index_base, or null when there is none or it is not a period. */
    LocalDate baseStart() {
        Map.Entry<LocalDate, Integer> base = indexBase.isEmpty() ? null : period(indexBase);
        return base == null ? null : base.getKey();
    }

    static LocalDate start(LocalDate day, int perYear) {
        int months = 12 / perYear;
        return LocalDate.of(day.getYear(), (day.getMonthValue() - 1) / months * months + 1, 1);
    }

    static LocalDate shift(LocalDate day, int months) {
        return day.withDayOfMonth(1).plusMonths(months);
    }

    private static LocalDate end(LocalDate start, int perYear) {
        return shift(start, 12 / perYear).minusDays(1);
    }

    private static String label(LocalDate start, Integer perYear) {
        if (perYear == null) {
            return start.toString();
        }
        switch (perYear) {
            case 1:
                return "" + start.getYear();
            case 4:
                return start.getYear() + "-Q" + ((start.getMonthValue() - 1) / 3 + 1);
            case 2:
                return start.getYear() + "-S" + ((start.getMonthValue() - 1) / 6 + 1);
            default:
                return start.toString().substring(0, 7);
        }
    }

    private static int key(LocalDate start, int perYear) {
        return start.getYear() * perYear + (start.getMonthValue() - 1) / (12 / perYear);
    }

    private static String name(Integer perYear, boolean french) {
        String[] names = perYear == null ? null : FREQUENCIES.get(perYear);
        return names != null ? names[french ? 1 : 0]
                : french ? "quotidienne, hebdomadaire ou irrégulière" : "daily, weekly or irregular";
    }

    private static long days(LocalDate from, LocalDate to) {
        return ChronoUnit.DAYS.between(from, to);
    }

    private static List<Long> gaps(List<LocalDate> ordered) {
        List<Long> out = new ArrayList<>();
        for (int i = 1; i < ordered.size(); i++) {
            out.add(days(ordered.get(i - 1), ordered.get(i)));
        }
        out.sort(null);
        return out;
    }

    /** Periods per year from the usual distance between the dates, or null. */
    static Integer spacing(List<LocalDate> dates) {
        List<Long> gaps = gaps(new ArrayList<>(new TreeSet<>(dates)));
        if (gaps.isEmpty()) {
            return null;
        }
        long gap = gaps.get(gaps.size() / 2);
        return gap >= 27 && gap <= 32 ? Integer.valueOf(12)
                : gap >= 58 && gap <= 63 ? Integer.valueOf(6)
                : gap >= 88 && gap <= 93 ? Integer.valueOf(4)
                : gap >= 180 && gap <= 185 ? Integer.valueOf(2)
                : gap >= 364 && gap <= 367 ? Integer.valueOf(1) : null;
    }

    // History to fetch ------------------------------------------------------------

    Integer outPerYear(Integer source) {
        return frequency.isEmpty() ? source : PER_YEAR.get(frequency);
    }

    int lag(String applied, Integer perYear) {
        int smoothing = smooths(applied) ? Math.max(window - 1, 0) : 0;
        switch (applied) {
            case "diff":
            case "pct_change":
            case "annualized_pct_change":
                return 1 + smoothing;
            case "yoy_diff":
            case "yoy_pct_change":
                return (perYear == null ? 0 : perYear) + smoothing;
            case "moving_average":
                return Math.max((window == null ? 1 : window) - 1, 0);
            default:
                return 0;
        }
    }

    /** Months to read before the first period asked for. */
    int extraMonths(Integer out) {
        if (out == null) {
            return transform.equals("level") ? 0 : 1;
        }
        return lag(transform, out) * (12 / out) + (frequency.isEmpty() ? 0 : 12 / out);
    }

    /** Published periods to read so that `latest` computed ones come out. */
    long periodsNeeded(long latest, Integer source) {
        Integer out = outPerYear(source);
        long all = latest + lag(transform, out);
        if (source == null || out == null) {
            return all;
        }
        int ratio = Math.floorDiv(source, out);
        return all * ratio + ratio - 1;
    }

    // What the units say -----------------------------------------------------------

    private static Pattern any(String text) {
        return Pattern.compile(text, Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE | Pattern.UNICODE_CHARACTER_CLASS);
    }

    private static final Pattern PER_POPULATION =
            any("\\b(?:per|pour)\\s+(?:10{0,2}[,\\s]?000(?:[,\\s]?000)?|million)\\b");
    private static final Pattern VITAL_RATE = any("\\b(?:fertility|birth|death|mortality) rates?\\b|\\bf[ée]condit[ée]\\b|"
            + "\\btaux de (?:natalit[ée]|mortalit[ée])");
    private static final Pattern PERCENT = any("percent|pourcent|\\bbasis points?\\b|points de base|^%$");
    private static final Pattern INDEX_UNIT = any("=\\s*100\\b|\\bindex\\b|\\bindice\\b");
    private static final Pattern ANNUAL_RATE = any("\\bat annual rates?\\b|\\btaux annuels?\\b|\\bsaar\\b");
    private static final Pattern RATE_WORD = any("\\b(?:rates?|taux)\\b");
    private static final Pattern EXCHANGE_UNIT = any("canadian dollars per (?!capita|person|head)|dollars? per canadian dollar|"
            + "per unit of foreign currency|dollars canadiens par (?!habitant|personne|t[êe]te)");
    private static final Pattern INDEX_TITLE = any("\\b(?:BCPI|IPPB)\\b|\\bprice index\\b|\\bindice des prix\\b");

    /** Whether a unit is a percentage or a rate in percent; a bare "Rate" needs the series' title. */
    static boolean rateUnit(String unit, String title) {
        String text = unit.trim().toLowerCase(java.util.Locale.ROOT);
        return PERCENT.matcher(text).find() || (text.equals("rate") || text.equals("taux"))
                && !PER_POPULATION.matcher(title).find() && !VITAL_RATE.matcher(title).find();
    }

    private static boolean index(String unit, String title) {
        return unit.isEmpty() ? INDEX_TITLE.matcher(title).find() : INDEX_UNIT.matcher(unit).find();
    }

    private static void checkSum(boolean rate, String unit, String title, Words w) {
        boolean annual = ANNUAL_RATE.matcher(unit + " " + title).find();
        boolean index = index(unit, title);
        if (!rate && !annual && !index && !RATE_WORD.matcher(unit).find() && !EXCHANGE_UNIT.matcher(unit).find()) {
            return;
        }
        String en = annual ? "is at annual rates (each value is already a year's worth)"
                : index ? "is an index" : "is a rate or a percentage";
        String fr = annual ? "est au taux annuel (chaque valeur représente déjà une année)"
                : index ? "est un indice" : "est un taux ou un pourcentage";
        throw w.typed(Words.INVALID,
                "aggregation='sum' would give a wrong figure: this series " + en + ". Fix: use aggregation='average'.",
                "aggregation='sum' donnerait un chiffre faux : cette série " + fr + ". Solution : utilisez aggregation='average'.");
    }

    // Aggregation -----------------------------------------------------------------

    /** The exact sum, rounded once. */
    private static double sum(List<Double> values) {
        BigDecimal total = BigDecimal.ZERO;
        for (double value : values) {
            total = total.add(new BigDecimal(value));
        }
        return total.doubleValue();
    }

    private static long edge(List<Long> gaps) {
        if (gaps.isEmpty()) {
            return EDGE_DAYS;
        }
        long usual = gaps.get(gaps.size() / 2);
        return Math.max(EDGE_DAYS, usual > 27 ? usual + 1 : usual - 1);
    }

    private static List<LocalDate> dates(List<Point> points) {
        return points.stream().map(point -> point.day).collect(Collectors.toList());
    }

    private List<Point> aggregate(List<Point> points, Integer source, int target, Set<LocalDate> incomplete, Words w) {
        if (source != null && (source < target || source % target != 0)) {
            throw w.typed(Words.INVALID,
                    "A " + name(source, false) + " series cannot be aggregated to " + name(target, false) + ".",
                    "Une série " + name(source, true) + " ne peut pas être agrégée en fréquence " + name(target, true) + ".");
        }
        Map<LocalDate, List<Point>> groups = new LinkedHashMap<>();
        points.forEach(point -> groups.computeIfAbsent(start(point.day, target), day -> new ArrayList<>()).add(point));
        List<Point> out = new ArrayList<>();
        if (groups.isEmpty()) {
            return out;
        }
        LocalDate firstDay = points.get(0).day;
        LocalDate lastDay = points.get(points.size() - 1).day;
        List<LocalDate> starts = new ArrayList<>(groups.keySet());
        List<Long> gaps = gaps(dates(points));
        long edge = edge(gaps);
        long hole = gaps.isEmpty() ? Long.MAX_VALUE : Math.max(2 * EDGE_DAYS, 3 * gaps.get(gaps.size() / 2));
        List<LocalDate[]> holes = new ArrayList<>();
        for (int i = 1; i < points.size(); i++) {
            if (days(points.get(i - 1).day, points.get(i).day) > hole) {
                holes.add(new LocalDate[] {points.get(i - 1).day, points.get(i).day});
            }
        }
        for (Map.Entry<LocalDate, List<Point>> group : groups.entrySet()) {
            LocalDate start = group.getKey();
            List<Point> members = group.getValue();
            List<Double> values = members.stream().map(p -> p.value).filter(v -> v != null).collect(Collectors.toList());
            boolean whole;
            if (source != null) {
                whole = members.stream().map(p -> start(p.day, source)).distinct().count() >= source / target;
            } else {
                LocalDate end = end(start, target);
                boolean cutStart = start.equals(starts.get(0)) && days(start, firstDay) > edge;
                boolean cutEnd = start.equals(starts.get(starts.size() - 1)) && days(lastDay, end) > edge;
                boolean inHole = holes.stream().anyMatch(h -> h[0].isBefore(end) && h[1].isAfter(start)
                        && days(h[0].isAfter(start) ? h[0] : start, h[1].isBefore(end) ? h[1] : end) > edge);
                whole = !cutStart && !cutEnd && !inHole;
            }
            if (!whole) {
                incomplete.add(start);
            }
            boolean allThere = values.size() == members.size();
            if (!whole || (source != null ? !allThere : values.isEmpty() || aggregation.equals("sum") && !allThere)) {
                out.add(new Point(start, null));
            } else if (aggregation.equals("sum")) {
                out.add(new Point(start, sum(values)));
            } else if (aggregation.equals("end_of_period")) {
                out.add(new Point(start, values.get(values.size() - 1)));
            } else {
                out.add(new Point(start, sum(values) / values.size()));
            }
        }
        return out;
    }

    // Transforms --------------------------------------------------------------------

    private double base(List<Point> levels, Integer perYear, Words w) {
        Map.Entry<LocalDate, Integer> base = period(indexBase);
        String asked = Words.quote(indexBase);
        if (base == null) {
            throw w.typed(Words.INVALID,
                    "index_base " + asked + " is not a period: use 2020, 2020-Q1, 2020-01 or 2020-01-15.",
                    "index_base " + asked + " n'est pas une période : utilisez 2020, 2020-Q1, 2020-01 ou 2020-01-15.");
        }
        LocalDate first = base.getKey();
        int basePerYear = base.getValue();
        LocalDate last = basePerYear == 0 ? first : end(first, basePerYear);
        if (basePerYear != 0 && perYear != null && basePerYear > perYear) {
            throw w.typed(Words.INVALID,
                    "index_base " + asked + " is shorter than one period of this " + name(perYear, false)
                            + " series; use a whole period or a year.",
                    "index_base " + asked + " est plus court qu'une période de cette série " + name(perYear, true)
                            + " ; utilisez une période entière ou une année.");
        }
        List<Point> inside = levels.stream().filter(p -> !p.day.isBefore(first) && !p.day.isAfter(last))
                .collect(Collectors.toList());
        List<Double> present = inside.stream().map(p -> p.value).filter(v -> v != null).collect(Collectors.toList());
        int expected = perYear != null && basePerYear != 0 ? perYear / basePerYear : 0;
        long edge = edge(gaps(dates(levels)));
        boolean partial = perYear == null && basePerYear != 0 && !inside.isEmpty()
                && (days(first, inside.get(0).day) > edge || days(inside.get(inside.size() - 1).day, last) > edge);
        if (present.isEmpty() || present.size() < inside.size() || present.size() < expected || partial) {
            throw w.typed(Words.INVALID,
                    "index_base " + asked + " has no complete data in this series: pick a period it covers (the tool fetches"
                            + " back to it).",
                    "index_base " + asked + " n'a pas de données complètes dans cette série : choisissez une période qu'elle"
                            + " couvre (l'outil remonte jusqu'à elle).");
        }
        return sum(present) / present.size();
    }

    private String mean(String variable) {
        List<String> terms = new ArrayList<>();
        for (int k = window - 1; k > 0; k--) {
            terms.add(variable + "_{t-" + k + "}");
        }
        terms.add(variable + "_t");
        if (window > 4) {
            terms = List.of(terms.get(0), "...", terms.get(terms.size() - 2), terms.get(terms.size() - 1));
        }
        return "mean(" + String.join(", ", terms) + ")";
    }

    private String formula(String applied, Integer perYear, Integer source, Words w) {
        boolean yearAgo = applied.startsWith("yoy_");
        String expression;
        switch (applied) {
            case "level":
                expression = "x_t";
                break;
            case "diff":
                expression = "x_t - x_{t-1}";
                break;
            case "pct_change":
                expression = "100 * (x_t / x_{t-1} - 1)";
                break;
            case "yoy_diff":
                expression = "x_t - x_{t-" + perYear + "}";
                break;
            case "yoy_pct_change":
                expression = "100 * (x_t / x_{t-" + perYear + "} - 1)";
                break;
            case "annualized_pct_change":
                expression = "100 * ((x_t / x_{t-1})^" + perYear + " - 1)";
                break;
            case "index":
                expression = "100 * x_t / x_base";
                break;
            default:
                expression = mean("x");
        }
        String called = applied.equals("moving_average") ? "moving_average_" + window : applied;
        boolean smoothing = smooths(applied);
        StringBuilder en = new StringBuilder("Computed by MapleStats: ");
        StringBuilder fr = new StringBuilder("Calculé par MapleStats : ");
        if (smoothing && perYear != null) {
            en.append("moving average over ").append(window).append(' ').append(PERIODS.get(perYear)[0]).append(" of ")
                    .append(called).append(" = ").append(mean("y")).append(", y_t = ").append(expression);
            fr.append("moyenne mobile sur ").append(window).append(' ').append(span(perYear)).append(" de ")
                    .append(called).append(" = ").append(mean("y")).append(", y_t = ").append(expression);
        } else {
            en.append(called).append(" = ").append(expression);
            fr.append(called).append(" = ").append(expression);
        }
        if (perYear != null) {
            en.append(", t in ").append(PERIODS.get(perYear)[0]);
            fr.append(", t en ").append(PERIODS.get(perYear)[1]);
        } else if (!applied.equals("level")) {
            en.append(", t-1 = the previous observation");
            fr.append(", t-1 = l'observation précédente");
        }
        if (yearAgo) {
            en.append(" (the same period a year earlier, matched by date)");
            fr.append(" (la même période un an plus tôt, appariée par date)");
        }
        if (applied.equals("index")) {
            en.append(", x_base = average level over ").append(indexBase);
            fr.append(", x_base = niveau moyen sur ").append(indexBase);
        }
        if (applied.equals("moving_average")) {
            en.append(" (trailing, periods matched by date; null if any of them is missing)");
            fr.append(" (moyenne passée, périodes appariées par date ; nulle s'il en manque une)");
        }
        if (smoothing) {
            en.append("; the mean is trailing, periods matched by date, null if any y is missing");
            fr.append(" ; moyenne passée, périodes appariées par date, nulle s'il manque un y");
        }
        if (!frequency.isEmpty()) {
            boolean total = aggregation.equals("sum");
            boolean last = aggregation.equals("end_of_period");
            en.append("; x = ").append(total ? "sum" : last ? "last value" : "average").append(" of the ")
                    .append(name(source, false)).append(" values in each ").append(name(perYear, false)).append(" period");
            fr.append(" ; x = ").append(total ? "somme" : last ? "dernière valeur" : "moyenne").append(" des valeurs (fréquence ")
                    .append(name(source, true)).append(") de chaque période (fréquence ").append(name(perYear, true)).append(")");
        }
        return w.pick(en.toString(), fr.toString());
    }

    private static String span(int perYear) {
        return perYear == 1 ? "ans" : PERIODS.get(perYear)[1];
    }

    private static Double change(String applied, Double current, Double lagged, Integer perYear) {
        if (current == null || lagged == null) {
            return null;
        }
        if (applied.equals("diff") || applied.equals("yoy_diff")) {
            return current - lagged;
        }
        // From a negative base the ratio flips the sign, so a percent change is left missing.
        if (lagged <= 0) {
            return null;
        }
        double ratio = current / lagged;
        if (applied.equals("annualized_pct_change")) {
            return ratio < 0 || perYear == null ? null : Double.valueOf(100 * (Math.pow(ratio, perYear) - 1));
        }
        return 100 * (ratio - 1);
    }

    private List<Double> trailing(List<Point> levels, List<Double> values, int perYear) {
        Map<Integer, Double> byKey = new HashMap<>();
        for (int i = 0; i < levels.size(); i++) {
            byKey.put(key(levels.get(i).day, perYear), values.get(i));
        }
        List<Double> out = new ArrayList<>();
        for (Point level : levels) {
            List<Double> span = new ArrayList<>();
            for (int k = 0; k < window; k++) {
                Double value = byKey.get(key(level.day, perYear) - k);
                if (value != null) {
                    span.add(value);
                }
            }
            out.add(span.size() == window ? Double.valueOf(sum(span) / window) : null);
        }
        return out;
    }

    private boolean nulled(List<Point> levels, List<Double> bases, List<LocalDate> returned, DoublePredicate test,
            Integer perYear, boolean smoothing) {
        Set<LocalDate> hit = new HashSet<>();
        for (int i = 0; i < levels.size(); i++) {
            if (levels.get(i).value != null && bases.get(i) != null && test.test(bases.get(i))) {
                hit.add(levels.get(i).day);
            }
        }
        if (smoothing && perYear != null && !hit.isEmpty()) {
            Set<Integer> keys = hit.stream().map(day -> key(day, perYear)).collect(Collectors.toSet());
            return returned.stream().anyMatch(day -> {
                for (int k = 0; k < window; k++) {
                    if (keys.contains(key(day, perYear) - k)) {
                        return true;
                    }
                }
                return false;
            });
        }
        return returned.stream().anyMatch(hit::contains);
    }

    /** The output period that the data end inside, or null. */
    private static LocalDate running(List<Point> points, Integer source, Integer out) {
        if (points.isEmpty() || source == null || out == null || source.equals(out)) {
            return null;
        }
        LocalDate last = points.get(points.size() - 1).day;
        LocalDate start = start(last, out);
        return start(last, source).isBefore(shift(start, 12 / out - 12 / source)) ? start : null;
    }

    /**
     * The computed series, as the server writes it: from levels that reach back far enough for the
     * lag to the periods between `from` and `to`, or the latest `latest`.
     */
    Map<String, Object> compute(List<Point> all, Integer source, boolean rate, String units, String title,
            LocalDate from, LocalDate to, Integer latest, Words w) {
        List<Point> points = new ArrayList<>(all);
        points.sort((a, b) -> a.day.compareTo(b.day));
        Integer out = outPerYear(source);
        List<Object> notes = new ArrayList<>();
        Set<LocalDate> incomplete = new HashSet<>();
        List<Point> levels;
        if (frequency.isEmpty()) {
            levels = points.stream().map(p -> new Point(out == null ? p.day : start(p.day, out), p.value))
                    .collect(Collectors.toList());
        } else {
            if (source != null && out > source) {
                throw w.typed(Words.INVALID,
                        "frequency=" + Words.quote(frequency) + " is finer than this " + name(source, false)
                                + " series; MapleStats only aggregates to a lower frequency.",
                        "frequency=" + Words.quote(frequency) + " est plus fine que cette série " + name(source, true)
                                + " ; MapleStats agrège seulement vers une fréquence plus basse.");
            }
            if (aggregation.equals("sum") && !out.equals(source)) {
                checkSum(rate, units, title, w);
            }
            levels = aggregate(points, source, out, incomplete, w);
        }
        if (!indexBase.isEmpty() && !transform.equals("index")) {
            throw w.typed(Words.INVALID, "index_base only applies to transform='index'.",
                    "index_base ne s'applique qu'à transform='index'.");
        }
        check(w);

        String applied = transform;
        if (rate && PERCENT_CHANGES.contains(transform)) {
            applied = transform.equals("yoy_pct_change") ? "yoy_diff" : "diff";
            String unit = units.isEmpty() ? "" : " (" + units + ")";
            boolean annualized = transform.equals("annualized_pct_change");
            notes.add(w.pick(
                    "This series is already a percentage or rate" + unit + ", so a percent change of it would be misleading: "
                            + transform + " was computed as " + applied + ", the change in percentage points."
                            + (annualized ? " It is not annualized." : ""),
                    "Cette série est déjà un pourcentage ou un taux" + unit + " ; une variation en pourcentage serait"
                            + " trompeuse : " + transform + " a été calculé comme " + applied + ", la variation en points de"
                            + " pourcentage." + (annualized ? " Elle n'est pas annualisée." : "")));
        }
        boolean smoothing = smooths(applied);
        boolean calendar = applied.startsWith("yoy_") || applied.equals("annualized_pct_change")
                || applied.equals("moving_average");
        if ((calendar || smoothing) && out == null) {
            String asked = "transform=" + Words.quote(transform);
            throw w.typed(Words.INVALID,
                    asked + (smoothing ? " with window=" + window : "") + " needs a monthly, quarterly or annual series; this"
                            + " one is daily, weekly or irregular. Add frequency='monthly' (or quarterly, annual) to"
                            + " aggregate it first.",
                    asked + (smoothing ? " avec window=" + window : "") + " exige une série mensuelle, trimestrielle ou"
                            + " annuelle ; celle-ci est quotidienne, hebdomadaire ou irrégulière. Ajoutez"
                            + " frequency='monthly' (ou quarterly, annual) pour l'agréger d'abord.");
        }
        if (transform.equals("index") && indexBase.isEmpty()) {
            throw w.typed(Words.INVALID,
                    "transform='index' needs index_base, the period set to 100 (e.g. 2020 or 2020-01).",
                    "transform='index' exige index_base, la période ramenée à 100 (p. ex. 2020 ou 2020-01).");
        }

        // The level each percent change divides by, to say which ones a zero or a negative one left missing.
        List<Double> bases = new ArrayList<>();
        List<Double> values = new ArrayList<>();
        if (applied.equals("level") || applied.equals("index") || applied.equals("moving_average")) {
            levels.forEach(level -> {
                bases.add(null);
                values.add(level.value);
            });
            if (applied.equals("index")) {
                double base = base(levels, out, w);
                values.replaceAll(value -> value == null || base == 0 ? null : Double.valueOf(100 * value / base));
            }
        } else {
            Map<Integer, Double> byKey = new HashMap<>();
            if (out != null) {
                levels.forEach(level -> byKey.put(key(level.day, out), level.value));
            }
            int lag = applied.startsWith("yoy_") ? out : 1;
            for (int i = 0; i < levels.size(); i++) {
                bases.add(out != null ? byKey.get(key(levels.get(i).day, out) - lag) : i == 0 ? null : levels.get(i - 1).value);
                values.add(change(applied, levels.get(i).value, bases.get(i), out));
            }
        }
        List<Double> computed = smoothing || applied.equals("moving_average") ? trailing(levels, values, out) : values;

        List<Integer> rows = new ArrayList<>();
        LocalDate first = from == null || out == null ? from : start(from, out);
        for (int i = 0; i < levels.size(); i++) {
            LocalDate day = levels.get(i).day;
            if ((first == null || !day.isBefore(first)) && (to == null || !day.isAfter(to))) {
                rows.add(i);
            }
        }
        String dropped = "";
        if (latest != null) {
            LocalDate running = frequency.isEmpty() ? null : running(points, source, out);
            if (running != null && !rows.isEmpty() && levels.get(rows.get(rows.size() - 1)).day.equals(running)) {
                dropped = label(running, out);
                rows.remove(rows.size() - 1);
            }
            rows = rows.subList(Math.max(0, rows.size() - latest), rows.size());
        }

        List<LocalDate> returned = rows.stream().map(row -> levels.get(row).day).collect(Collectors.toList());
        if (PERCENT_CHANGES.contains(applied)) {
            if (nulled(levels, bases, returned, base -> base == 0, out, smoothing)) {
                notes.add(w.pick("A percent change from a level of 0 is undefined and left null.",
                        "Une variation en pourcentage à partir d'un niveau nul est indéfinie et laissée nulle."));
            }
            if (nulled(levels, bases, returned, base -> base < 0, out, smoothing)) {
                notes.add(w.pick(
                        "A percent change from a negative level is undefined and left null; transform='diff' (or 'yoy_diff')"
                                + " gives the change in the series' own units.",
                        "Une variation en pourcentage à partir d'un niveau négatif est indéfinie et laissée nulle ;"
                                + " transform='diff' (ou 'yoy_diff') donne la variation dans les unités de la série."));
            }
        }
        if (applied.equals("moving_average")) {
            notes.add(w.pick(
                    "Trailing moving average: each value is the mean of its period and the " + (window - 1) + " before it"
                            + " (MapleStats does not compute a centred one). A period whose window reaches a missing or"
                            + " unpublished period is null."
                            + (rate ? " The series is a percentage or rate: its moving average is in the same unit, so no"
                                    + " percentage-point conversion applies." : ""),
                    "Moyenne mobile passée : chaque valeur est la moyenne de sa période et des " + (window - 1)
                            + " précédentes (MapleStats ne calcule pas de moyenne centrée). Une période dont la fenêtre touche"
                            + " une période manquante ou non publiée est nulle."
                            + (rate ? " La série est un pourcentage ou un taux : sa moyenne mobile est dans la même unité,"
                                    + " sans conversion en points de pourcentage." : "")));
        }
        if (smoothing) {
            boolean inPoints = !applied.equals(transform);
            notes.add(w.pick(
                    "Moving average over " + window + " " + PERIODS.get(out)[0] + " of " + applied
                            + (inPoints ? " (percentage-point changes, see above)" : "") + ": the change is computed first,"
                            + " then each value is the mean of the change in its period and the " + (window - 1)
                            + " before it (trailing, not centred). A period whose window reaches a missing change is null.",
                    "Moyenne mobile sur " + window + " " + span(out) + " de " + applied
                            + (inPoints ? " (variations en points de pourcentage, voir plus haut)" : "") + " : la variation est"
                            + " calculée d'abord, puis chaque valeur est la moyenne de la variation de sa période et des "
                            + (window - 1) + " précédentes (moyenne passée, non centrée). Une période dont la fenêtre touche"
                            + " une variation manquante est nulle."));
        }
        String cut = returned.stream().filter(incomplete::contains).map(day -> label(day, out)).sorted()
                .collect(Collectors.joining(", "));
        if (!cut.isEmpty()) {
            notes.add(w.pick(
                    "Not aggregated, the data do not cover the whole period: " + cut + " (left null rather than a"
                            + " partial-period figure).",
                    "Non agrégé, les données ne couvrent pas toute la période : " + cut + " (laissé nul plutôt qu'un chiffre"
                            + " sur une période partielle)."));
        }
        if (!dropped.isEmpty()) {
            notes.add(w.pick(
                    "Not aggregated, the data end before the end of the period: " + dropped + " (left out: the latest periods"
                            + " asked for count complete periods only).",
                    "Non agrégé, les données s'arrêtent avant la fin de la période : " + dropped + " (laissée de côté : les"
                            + " dernières périodes demandées ne comptent que les périodes complètes)."));
        }

        String unit;
        if (applied.equals("diff") || applied.equals("yoy_diff")) {
            unit = rate ? w.pick("percentage points", "points de pourcentage")
                    : units.isEmpty() ? w.pick("the series' own units", "les unités de la série") : units;
        } else if (PERCENT_CHANGES.contains(applied)) {
            unit = w.pick("percent", "pourcentage");
        } else if (applied.equals("index")) {
            unit = w.pick("index, " + indexBase + "=100", "indice, " + indexBase + "=100");
        } else {
            unit = units.isEmpty() ? w.pick("as published", "tel que publié") : units;
        }

        List<Object> written = new ArrayList<>();
        for (int row : rows) {
            Point level = levels.get(row);
            Double value = computed.get(row);
            written.add(Client.map("period", label(level.day, out), "ref_date", level.day.toString(), "level", level.value,
                    "value", value == null ? null : new BigDecimal(value).setScale(10, RoundingMode.HALF_EVEN).doubleValue()));
        }
        return Client.map(
                "requested_transform", transform,
                "transform", applied,
                "frequency", w.pick(name(out, false), name(out, true)),
                "periods_per_year", out == null ? null : Long.valueOf(out),
                "source_periods_per_year", source == null ? null : Long.valueOf(source),
                "aggregation", frequency.isEmpty() ? null : aggregation,
                "window", smoothing || applied.equals("moving_average") ? Long.valueOf(window) : null,
                "formula", formula(applied, out, source, w),
                "unit", unit,
                "notes", notes,
                "points", written);
    }
}
