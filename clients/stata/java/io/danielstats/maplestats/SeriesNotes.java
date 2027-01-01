package io.danielstats.maplestats;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

/**
 * What Statistics Canada's own metadata says about reading a series, one sentence per point and only
 * when it applies: the same rules as the MapleStats server's wds/auto_notes.py.
 */
final class SeriesNotes {
    static final int NOT_AVAILABLE = 1;
    private static final int CAUTION = 7;
    private static final int UNRELIABLE = 8;
    private static final Set<Integer> YEARLY = Set.of(12, 13, 14, 15, 16, 17);
    private static final Set<Integer> DAILY = Set.of(1, 2, 4, 21);
    private static final Set<Integer> SUB_ANNUAL = Set.of(1, 2, 4, 6, 7, 9, 11, 19, 20, 21);
    private static final int MOST_PERIODS = 6;

    /** The fitness rule that already says that chained dollars do not add up. */
    private static final String CHAINED_RULE = "gdp-industry-vs-expenditure";

    private static final Pattern MOVING = any("(?:(\\w+)-month )?moving average");
    private static final Pattern CHAINED = any("chained \\((\\d{4})\\) dollars");
    private static final Pattern CONSTANT = any("(?:\\d{4} )?constant (?:dollars|prices)");
    private static final Pattern NOT_SUM = any("not (?:always )?equal to the sum of (?:their|its|the) components");
    private static final Pattern REPLACED = any("replaced by (?:the )?(?:new )?table (\\d{2}-\\d{2}-\\d{4})(?:-\\d{2})?");
    private static final Pattern PERCENT_CHANGE = any("\\bper(?:cent|centage) change\\b");
    private static final Pattern CONTRIBUTIONS = any("\\bcontributions? to per(?:cent|centage) change");
    private static final Pattern ANNUALIZED = any("annuali[sz]ed");
    private static final Pattern ANNUAL_RATES = any("\\bat annual rates?\\b");
    private static final Pattern LESS = any("^\\s*less\\s*:\\s*");
    private static final Pattern LESS_FR = any("^\\s*moins\\s*:\\s*");
    private static final Pattern UNADJUSTED = any("\\bnot seasonally adjusted|unadjusted");
    private static final Map<String, String> NUMBERS_FR =
            Map.of("three", "trois", "six", "six", "twelve", "douze", "two", "deux");

    private static final String AGGREGATE = "Industrial aggregate including unclassified businesses";
    private static final String AGGREGATE_WITHOUT = "Industrial aggregate excluding unclassified businesses";

    private final Words w;

    SeriesNotes(Words w) {
        this.w = w;
    }

    private static Pattern any(String text) {
        return Pattern.compile(text, Pattern.CASE_INSENSITIVE);
    }

    /** A dimension of a table and the member that a series has in it. */
    static final class Member {
        final Map<String, Object> dimension;
        final Map<String, Object> member;

        Member(Map<String, Object> dimension, Map<String, Object> member) {
            this.dimension = dimension;
            this.member = member;
        }

        String english() {
            return Json.text(member.get("memberNameEn"));
        }

        List<Map<String, Object>> others() {
            return objects(dimension.get("member"));
        }
    }

    static List<Map<String, Object>> objects(Object list) {
        return Json.array(list).stream().map(Json::object).collect(Collectors.toList());
    }

    static int whole(Object value) {
        return value instanceof Number ? ((Number) value).intValue() : value == null || value.equals("") ? 0
                : Integer.parseInt(value.toString().trim());
    }

    static List<Member> members(Map<String, Object> cube, String coordinate) {
        String[] ids = coordinate.split("\\.");
        List<Member> out = new ArrayList<>();
        for (Map<String, Object> dimension : objects(cube.get("dimension"))) {
            int position = whole(dimension.get("dimensionPositionId"));
            if (position > ids.length || ids[position - 1].isEmpty() || ids[position - 1].equals("0")) {
                continue;
            }
            int wanted = Integer.parseInt(ids[position - 1]);
            objects(dimension.get("member")).stream().filter(member -> whole(member.get("memberId")) == wanted).findFirst()
                    .ifPresent(member -> out.add(new Member(dimension, member)));
        }
        return out;
    }

    private String name(Map<String, Object> member) {
        return w.own(member.get("memberNameEn"), member.get("memberNameFr"));
    }

    // Periods and flags ---------------------------------------------------------------

    private static String period(LocalDate day, int frequency) {
        return YEARLY.contains(frequency) ? "" + day.getYear()
                : DAILY.contains(frequency) ? day.toString()
                : frequency == 9 || frequency == 19 ? day.getYear() + "-Q" + ((day.getMonthValue() - 1) / 3 + 1)
                : day.toString().substring(0, 7);
    }

    private String periods(List<LocalDate> days, int frequency) {
        String text = days.stream().sorted().limit(MOST_PERIODS).map(day -> period(day, frequency))
                .collect(Collectors.joining(", "));
        int more = days.size() - MOST_PERIODS;
        return more <= 0 ? text : text + w.pick(" and " + more + " more", " et " + more + " autres");
    }

    private static LocalDate day(Map<String, Object> row) {
        return LocalDate.parse(Json.text(row.get("ref_period")));
    }

    /** The periods not available after the last one with any other status. */
    static List<LocalDate> trailing(List<Map<String, Object>> rows) {
        LocalDate last = null;
        for (Map<String, Object> row : rows) {
            if (whole(row.get("status_code")) != NOT_AVAILABLE && (last == null || day(row).isAfter(last))) {
                last = day(row);
            }
        }
        LocalDate published = last;
        return rows.stream().filter(row -> whole(row.get("status_code")) == NOT_AVAILABLE).map(SeriesNotes::day)
                .filter(day -> published == null || day.isAfter(published)).sorted().collect(Collectors.toList());
    }

    /** What the latest two-ended period covers, since its date shows only the first year. */
    String span(List<Map<String, Object>> rows) {
        Map<String, Object> latest = null;
        for (Map<String, Object> row : rows) {
            if (row.get("ref_period_span") != null && (latest == null || !day(row).isBefore(day(latest)))) {
                latest = row;
            }
        }
        if (latest == null) {
            return null;
        }
        int year = day(latest).getYear();
        String[] ends = Json.text(latest.get("ref_period_span")).split("/", 2);
        String start = ends[0];
        String end = ends[1];
        String first = start.substring(0, 4);
        String label = first.equals(end.substring(0, 4)) ? first : first + "/" + end.substring(0, 4);
        if (start.startsWith("01", 5)) {
            return w.pick(
                    "Each period has two ends: the value dated " + year + " is StatCan's " + label + ", not the calendar year "
                            + year + ". The table's footnotes give the months. Cite it as " + label + ".",
                    "Chaque période a deux bornes : la valeur datée de " + year + " est celle de " + label + " chez Statistique"
                            + " Canada, pas de l'année civile " + year + ". Les notes du tableau donnent les mois. Citez-la"
                            + " comme " + label + ".");
        }
        return w.pick(
                "Each period has two ends: the value dated " + year + " is StatCan's " + label + " and starts on " + start
                        + " (StatCan's dates: " + start + " to " + end + "). It is not the calendar year " + year
                        + ", nor the twelve months before " + start + ". Cite it as " + label + ".",
                "Chaque période a deux bornes : la valeur datée de " + year + " est celle de " + label + " chez Statistique"
                        + " Canada et commence le " + start + " (dates de Statistique Canada : du " + start + " au " + end
                        + "). Ce n'est ni l'année civile " + year + ", ni les douze mois avant le " + start + ". Citez-la comme "
                        + label + ".");
    }

    private static String capital(String text) {
        return text.substring(0, 1).toUpperCase(Locale.ROOT) + text.substring(1);
    }

    /** The periods flagged E, F or x, and the latest ones not available. */
    List<String> flags(List<Map<String, Object>> rows, int frequency) {
        List<LocalDate> caution = new ArrayList<>();
        List<LocalDate> unreliable = new ArrayList<>();
        List<LocalDate> suppressed = new ArrayList<>();
        for (Map<String, Object> row : rows) {
            if (whole(row.get("security_level_code")) == 1) {
                suppressed.add(day(row));
            } else if (whole(row.get("status_code")) == UNRELIABLE) {
                unreliable.add(day(row));
            } else if (whole(row.get("status_code")) == CAUTION) {
                caution.add(day(row));
            }
        }
        List<String> notes = new ArrayList<>();
        if (!caution.isEmpty()) {
            String when = periods(caution, frequency);
            notes.add(w.pick("Use with caution (E) for " + when + ": high sampling variability; say so when citing.",
                    "À utiliser avec prudence (E) pour " + when + " : forte variabilité d'échantillonnage ; signalez-le en"
                            + " citant."));
        }
        if (!unreliable.isEmpty() || !suppressed.isEmpty()) {
            List<String> en = new ArrayList<>();
            List<String> fr = new ArrayList<>();
            if (!unreliable.isEmpty()) {
                String when = periods(unreliable, frequency);
                en.add("too unreliable to be published (F) for " + when);
                fr.add("trop peu fiable pour être publié (F) pour " + when);
            }
            if (!suppressed.isEmpty()) {
                String when = periods(suppressed, frequency);
                en.add("suppressed for confidentiality (x) for " + when);
                fr.add("confidentiel (x) pour " + when);
            }
            notes.add(w.pick(capital(String.join("; ", en)) + ": do not report a figure for those periods.",
                    capital(String.join(" ; ", fr)) + " : ne donnez aucun chiffre pour ces périodes."));
        }
        List<LocalDate> missing = trailing(rows);
        if (!missing.isEmpty()) {
            String when = periods(missing, frequency);
            notes.add(w.pick(
                    "Not available (..) for " + when + ": StatCan has not published a value for these latest periods in this"
                            + " series (status 'not available for a specific reference period'). This does not establish"
                            + " table-wide non-publication; check other relevant members for the requested period. Do not"
                            + " estimate missing values.",
                    "Indisponible (..) pour " + when + " : Statistique Canada n'a pas publié de valeur pour ces dernières"
                            + " périodes dans cette série (statut « indisponible pour une période de référence précise »)."
                            + " Cela ne prouve pas que le tableau entier est indisponible ; vérifiez les autres membres"
                            + " pertinents pour la période demandée. N'estimez pas les valeurs manquantes."));
        }
        return notes;
    }

    /** The member to look at when an industry aggregate has no value for the latest periods. */
    String otherAggregate(Map<String, Object> cube, String coordinate) {
        for (Member own : members(cube, coordinate)) {
            if (!own.english().equals(AGGREGATE)) {
                continue;
            }
            for (Map<String, Object> other : own.others()) {
                if (!AGGREGATE_WITHOUT.equals(other.get("memberNameEn"))
                        || !Json.text(other.get("parentMemberId")).equals(Json.text(own.member.get("memberId")))
                        || Json.text(other.get("terminated")).equals("1")) {
                    continue;
                }
                String[] ids = coordinate.split("\\.");
                ids[whole(own.dimension.get("dimensionPositionId")) - 1] = Json.text(other.get("memberId"));
                String candidate = String.join(".", ids);
                return w.pick(
                        "This result concerns only this series: check coordinate " + candidate + " (industrial aggregate"
                                + " excluding unclassified businesses) for the same period before concluding; use it only if"
                                + " that coverage answers the question.",
                        "Ce résultat concerne uniquement cette série : vérifiez la coordonnée " + candidate + " (ensemble des"
                                + " industries excluant les entreprises non classifiées) pour la même période avant de"
                                + " conclure ; utilisez-la seulement si cette couverture répond à la question.");
            }
        }
        return null;
    }

    // The table and its members ---------------------------------------------------------

    /** Chained or constant dollars named by a member, or null: then the unit does not say it. */
    static String priceBasis(List<Member> members) {
        for (Member own : members) {
            Matcher chained = CHAINED.matcher(own.english());
            if (chained.find()) {
                return chained.group(1);
            }
            Matcher constant = CONSTANT.matcher(own.english());
            if (constant.find()) {
                return constant.group();
            }
        }
        return null;
    }

    private static boolean adjusted(List<String> names) {
        List<String> order = new ArrayList<>(names.subList(1, names.size()));
        order.add(names.get(0));
        for (String text : order) {
            if (UNADJUSTED.matcher(text).find()) {
                return false;
            }
            if (text.toLowerCase(Locale.ROOT).contains("seasonally adjusted")) {
                return true;
            }
        }
        return false;
    }

    private String moving(String number, boolean adjusted) {
        String word = number == null ? "" : number.toLowerCase(Locale.ROOT);
        if (adjusted) {
            String en = word.isEmpty() ? "several" : word;
            String fr = NUMBERS_FR.getOrDefault(en, en.equals("several") ? "plusieurs" : en);
            return w.pick(
                    capital(en) + "-month moving average, seasonally adjusted: each value averages " + en + " months, so"
                            + " consecutive values share most of them; say so when you report a change.",
                    "Moyenne mobile de " + fr + " mois, désaisonnalisée : chaque valeur couvre " + fr + " mois, et deux valeurs"
                            + " consécutives en partagent la plupart ; dites-le en rapportant une variation.");
        }
        if (word.isEmpty()) {
            return w.pick(
                    "Moving average: each value averages several periods, so compare it with the same period a year earlier,"
                            + " not with the previous one.",
                    "Moyenne mobile : chaque valeur couvre plusieurs périodes ; comparez-la à la même période un an plus tôt,"
                            + " pas à la précédente.");
        }
        String fr = NUMBERS_FR.getOrDefault(word, word);
        return w.pick(
                capital(word) + "-month moving average: each value averages " + word + " months, so compare it with the same"
                        + " months a year earlier, not with the previous month.",
                "Moyenne mobile de " + fr + " mois : chaque valeur couvre " + fr + " mois ; comparez-la aux mêmes mois un an"
                        + " plus tôt, pas au mois précédent.");
    }

    private String percentChange(List<Member> members, int frequency) {
        if (!SUB_ANNUAL.contains(frequency)
                || members.stream().noneMatch(own -> ANNUAL_RATES.matcher(own.english()).find())) {
            return null;
        }
        for (Member own : members) {
            String english = own.english().trim();
            if (!PERCENT_CHANGE.matcher(english).find() || ANNUALIZED.matcher(english).find()) {
                continue;
            }
            String name = name(own.member);
            boolean quarterly = frequency == 9 || frequency == 19;
            String en = quarterly ? "quarter" : frequency == 6 ? "month" : "period";
            String fr = quarterly ? "trimestre" : frequency == 6 ? "mois" : "période";
            int perYear = quarterly ? 4 : frequency == 6 ? 12 : 0;
            String tail = "";
            String tailFr = "";
            Map<String, Object> annualized = own.others().stream().filter(other -> {
                String text = Json.text(other.get("memberNameEn"));
                return text.trim().toLowerCase(Locale.ROOT).startsWith(english.toLowerCase(Locale.ROOT))
                        && ANNUALIZED.matcher(text).find();
            }).findFirst().orElse(null);
            if (annualized != null) {
                tail = " The table's '" + name(annualized) + "' member is the annualized figure.";
                tailFr = " Le membre « " + name(annualized) + " » du tableau donne le chiffre annualisé.";
            } else if (perYear > 0) {
                tail = " An annualized rate compounds it: ((1 + x/100)^" + perYear + " - 1) x 100; say which one you report.";
                tailFr = " Un taux annualisé le compose : ((1 + x/100)^" + perYear + " - 1) x 100 ; précisez lequel vous"
                        + " donnez.";
            }
            return w.pick(
                    "'" + name + "' is the change from the previous " + en + ", not an annualized rate: 'at annual rates'"
                            + " describes the levels only." + tail,
                    "« " + name + " » est la variation par rapport au " + fr + " précédent, pas un taux annualisé : « aux taux"
                            + " annuels » ne s'applique qu'aux niveaux." + tailFr);
        }
        return null;
    }

    private String lessLine(List<Member> members) {
        if (members.stream().noneMatch(own -> CONTRIBUTIONS.matcher(own.english()).find())) {
            return null;
        }
        for (Member own : members) {
            Map<Integer, Map<String, Object>> byId = new HashMap<>();
            own.others().forEach(member -> byId.put(whole(member.get("memberId")), member));
            Map<String, Object> line = own.member;
            Set<Integer> seen = new HashSet<>();
            while (line != null && !LESS.matcher(Json.text(line.get("memberNameEn"))).find()) {
                Object parent = line.get("parentMemberId");
                line = parent == null || !seen.add(whole(parent)) ? null : byId.get(whole(parent));
            }
            if (line == null) {
                continue;
            }
            String what = LESS.matcher(Json.text(line.get("memberNameEn"))).replaceFirst("").trim();
            String french = new Words(true).own(line.get("memberNameEn"), line.get("memberNameFr"));
            return w.pick(
                    "Contribution on a 'Less:' line ('" + name(line) + "'): StatCan publishes it with the sign of the change in "
                            + what + ", so a positive value means " + what + " rose, which lowered growth. Subtract it when"
                            + " adding the components up to the total.",
                    "Contribution d'une ligne « Moins : » (« " + name(line) + " ») : Statistique Canada la publie avec le signe"
                            + " de la variation de « " + LESS_FR.matcher(french).replaceFirst("").trim() + " » ; une valeur"
                            + " positive signifie une hausse, qui a réduit la croissance. Soustrayez-la pour retrouver le"
                            + " total à partir des composantes.");
        }
        return null;
    }

    private static String replacement(Map<String, Object> cube) {
        for (Map<String, Object> note : objects(cube.get("footnote"))) {
            if (whole(Json.object(note.get("link")).get("dimensionPositionId")) != 0) {
                continue;
            }
            Matcher found = REPLACED.matcher(Json.text(note.get("footnotesEn")));
            if (found.find()) {
                return found.group(1);
            }
        }
        return null;
    }

    /** Whether a footnote of the series says that its table's totals are not the sum of their parts. */
    private static boolean saysNotSum(Map<String, Object> cube, List<Member> members) {
        for (Map<String, Object> note : objects(cube.get("footnote"))) {
            Map<String, Object> link = Json.object(note.get("link"));
            int position = whole(link.get("dimensionPositionId"));
            int member = whole(link.get("memberId"));
            boolean mine = position == 0 || member == 0 || members.stream().anyMatch(
                    own -> whole(own.dimension.get("dimensionPositionId")) == position
                            && whole(own.member.get("memberId")) == member);
            String text = Json.text(note.get("footnotesEn"));
            if (mine && NOT_SUM.matcher(text).find() && !text.toLowerCase(Locale.ROOT).contains("chained")) {
                return true;
            }
        }
        return false;
    }

    private String seasonal(String title, List<Member> members) {
        for (Member own : members) {
            String low = own.english().trim().toLowerCase(Locale.ROOT);
            if (!low.startsWith("unadjusted") && !low.startsWith("not seasonally adjusted")) {
                continue;
            }
            String tail = afterComma(low);
            for (Map<String, Object> candidate : own.others()) {
                String other = Json.text(candidate.get("memberNameEn")).trim().toLowerCase(Locale.ROOT);
                if (!other.startsWith("seasonally adjusted") || !afterComma(other).equals(tail)) {
                    continue;
                }
                String name = name(candidate);
                if (title.toLowerCase(Locale.ROOT).contains("seasonally adjusted")) {
                    String of = w.own(own.dimension.get("dimensionNameEn"), own.dimension.get("dimensionNameFr"));
                    return w.pick(
                            "Unadjusted series (" + of + ": '" + name(own.member) + "'), although the table title says"
                                    + " seasonally adjusted; the table also has '" + name + "', usually the headline for change"
                                    + " from one period to the next.",
                            "Série non désaisonnalisée (" + of + " : « " + name(own.member) + " »), même si le titre du tableau"
                                    + " dit désaisonnalisé ; le tableau a aussi « " + name + " », d'ordinaire celle qu'on"
                                    + " compare d'une période à l'autre.");
                }
                return w.pick(
                        "Unadjusted series; the table also has '" + name + "', usually the headline for change from one period"
                                + " to the next.",
                        "Série non désaisonnalisée ; le tableau a aussi « " + name + " », d'ordinaire celle qu'on compare"
                                + " d'une période à l'autre.");
            }
        }
        for (Member own : members) {
            if (!own.english().trim().toLowerCase(Locale.ROOT).startsWith("trend-cycle")) {
                continue;
            }
            for (Map<String, Object> other : own.others()) {
                if (Json.text(other.get("memberNameEn")).trim().equalsIgnoreCase("seasonally adjusted")) {
                    return w.pick(
                            "Trend-cycle series: a smoothed version of the seasonally adjusted series, revised as new periods"
                                    + " arrive; the headline is '" + name(other) + "'.",
                            "Série tendance-cycle : version lissée de la série désaisonnalisée, révisée à chaque nouvelle"
                                    + " période ; le chiffre principal est « " + name(other) + " ».");
                }
            }
        }
        return null;
    }

    private static String afterComma(String text) {
        int comma = text.indexOf(',');
        return comma < 0 ? "" : text.substring(comma + 1).trim();
    }

    /** The notes that the metadata of the table and the series call for. */
    List<String> metadata(Map<String, Object> cube, Map<String, Object> info, List<Member> members, Set<String> rules) {
        List<String> notes = new ArrayList<>();
        int frequency = whole(cube.get("frequencyCode"));
        String title = Json.text(cube.get("cubeTitleEn"));
        List<String> names = new ArrayList<>(Arrays.asList(title));
        members.forEach(own -> names.add(own.english()));
        names.stream().map(MOVING::matcher).filter(Matcher::find).findFirst()
                .ifPresent(found -> notes.add(moving(found.group(1), adjusted(names))));

        String basis = priceBasis(members);
        boolean chained = basis != null && basis.matches("\\d{4}");
        if (chained) {
            notes.add(rules.contains(CHAINED_RULE)
                    ? w.pick("Chained (" + basis + ") dollars: real (inflation-adjusted) values.",
                            "Dollars enchaînés (" + basis + ") : valeurs réelles (corrigées de l'inflation).")
                    : w.pick("Chained (" + basis + ") dollars: real values that are not additive, so components do not sum to"
                                    + " totals.",
                            "Dollars enchaînés (" + basis + ") : valeurs réelles non additives ; la somme des composantes ne"
                                    + " donne pas le total."));
        } else if (basis != null) {
            notes.add(w.pick(capital(basis) + ": inflation-adjusted (real) values, not current dollars.",
                    "Dollars constants : valeurs corrigées de l'inflation (réelles), pas des dollars courants."));
        }
        if (!chained && saysNotSum(cube, members)) {
            notes.add(w.pick(
                    "StatCan footnote: totals are not equal to the sum of their components; do not add components to get a"
                            + " total.",
                    "Note de StatCan : les totaux ne sont pas égaux à la somme de leurs composantes ; n'additionnez pas les"
                            + " composantes pour obtenir un total."));
        }
        notes.add(percentChange(members, frequency));
        notes.add(lessLine(members));

        if (Json.text(cube.get("archiveStatusCode")).equals("1")) {
            String by = replacement(cube);
            notes.add(by != null
                    ? w.pick("Table archived, no longer updated: StatCan replaced it with table " + by + ".",
                            "Tableau archivé, plus mis à jour : Statistique Canada l'a remplacé par le tableau " + by + ".")
                    : w.pick("Table archived, no longer updated: look for its current replacement before citing recent figures.",
                            "Tableau archivé, plus mis à jour : cherchez le tableau qui le remplace avant de citer des chiffres"
                                    + " récents."));
        } else if (Long.valueOf(1).equals(info.get("terminated"))
                || members.stream().anyMatch(own -> Long.valueOf(1).equals(own.member.get("terminated")))) {
            notes.add(w.pick("Series terminated: StatCan no longer updates it.",
                    "Série terminée : Statistique Canada ne la met plus à jour."));
        }
        if (SUB_ANNUAL.contains(frequency)) {
            notes.add(seasonal(title, members));
        }
        notes.removeIf(Objects::isNull);
        return notes;
    }
}
