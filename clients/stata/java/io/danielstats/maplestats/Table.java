package io.danielstats.maplestats;

import java.text.Normalizer;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * A Statistics Canada table, whose series are chosen by the names of their members.
 *
 * <p>Each dimension is an option named after it: `geography(Alberta)` picks member 10 of the
 * first dimension of table 14-10-0287, and one member per dimension makes a coordinate.
 */
public final class Table {
    // What maplestats table takes for itself, so no dimension is shown under these names.
    private static final Set<String> TAKEN = new HashSet<>(Arrays.asList(
            "clear", "append", "merge", "merge2", "frame", "wide", "long", "allvars", "rawdates", "tsset", "timevar",
            "cache", "last", "from", "to", "transform", "frequency", "aggregation", "index_base", "window", "lang",
            "names", "members", "latest", "refresh", "year", "month", "qtr",

            // Not options today: kept free, so that one added later renames no dimension.
            "all", "replace", "generate", "daterange", "if", "in", "by", "base", "keep", "force", "saving", "using",
            "language", "script",

            // The variables of a panel, which a dimension of the same name would overwrite.
            "date", "value", "level", "unit", "scale", "status", "symbol", "vector_id", "series_title"));
    private static final Pattern ACRONYM = Pattern.compile("\\(([A-Z]{3,})\\)");
    private static final int SHOWN = 12;

    // First members that stand for everyone, or for the figure itself rather than its error.
    private static final Pattern WHOLE = Pattern.compile("(Total|All|Both sexes|Les deux sexes|Ensemble|Estimate|Estimation"
            + "|15 years and over|15 ans et plus)( .*|,.*)?");

    public static final class Member {
        public final long id;
        public final Object parent;
        public final String name;
        private final String otherName;
        private final boolean ended;

        Member(Map<String, Object> fields) {
            id = (Long) fields.get("member_id");
            parent = fields.get("parent_member_id");
            name = named(fields, "member_name");
            otherName = Json.text(fields.get("member_name_" + (Text.french ? "en" : "fr")));
            ended = Boolean.TRUE.equals(fields.get("terminated"));
        }
    }

    public static final class Dimension {
        public final int position;
        public final String name;
        public final long count;
        public final List<Member> members = new ArrayList<>();
        public String option;
        private final List<String> keys = new ArrayList<>();

        Dimension(Map<String, Object> fields) {
            position = ((Long) fields.get("dimension_position_id")).intValue();
            name = named(fields, "dimension_name");
            count = fields.get("member_count") instanceof Long ? (Long) fields.get("member_count") : 0;
            keys.add(key(name));
            keys.add(key(Json.text(fields.get("dimension_name_" + (Text.french ? "en" : "fr")))));
            add(fields);
        }

        /** Members of one page of the table's metadata. */
        public void add(Map<String, Object> fields) {
            Json.array(fields.get("members")).forEach(member -> members.add(new Member(Json.object(member))));
        }
    }

    public final String number;
    public final String title;
    public final String span;
    public final List<Dimension> dimensions = new ArrayList<>();

    public Table(Map<String, Object> metadata) {
        number = number(Json.text(metadata.get("product_id")));
        title = named(metadata, "cube_title");
        span = month(metadata.get("cube_start_date")) + Text.of(" to ", " à ") + month(metadata.get("cube_end_date"));
        Json.array(metadata.get("dimensions")).forEach(item -> dimensions.add(new Dimension(Json.object(item))));
        Set<String> given = new HashSet<>(TAKEN);
        for (Dimension dimension : dimensions) {
            dimension.option = option(dimension, given);
            given.add(dimension.option);
        }
    }

    /** 14100287, 14-10-0287 or 1410028701 as 14-10-0287-01; other text as it is. */
    public static String number(String text) {
        String digits = text.replaceAll("[^0-9]", "");
        return digits.length() != 8 && digits.length() != 10 ? text
                : digits.substring(0, 2) + "-" + digits.substring(2, 4) + "-" + digits.substring(4, 8) + "-01";
    }

    static String month(Object date) {
        String text = Json.text(date);
        return text.length() < 7 ? text : text.substring(0, 7);
    }

    private static String named(Map<String, Object> fields, String field) {
        String wanted = Json.text(fields.get(field + (Text.french ? "_fr" : "_en")));
        return wanted.isEmpty() ? Json.text(fields.get(field + "_en")) : wanted;
    }

    /** Lower case without accents, for comparing what is typed with what the table says. */
    private static String fold(String text) {
        return Normalizer.normalize(text, Normalizer.Form.NFKD).replaceAll("\\p{M}", "")
                .toLowerCase(Locale.ROOT).replaceAll("\\s+", " ").trim();
    }

    private static String key(String name) {
        return fold(name).replaceAll("[^a-z0-9]+", "_").replaceAll("^_|_$", "");
    }

    /** The shortest clear name: naics, else the first word, else more words, else dim3. */
    private String option(Dimension dimension, Set<String> given) {
        List<String> candidates = new ArrayList<>();
        Matcher acronym = ACRONYM.matcher(dimension.name);
        if (acronym.find()) {
            candidates.add(acronym.group(1).toLowerCase(Locale.ROOT));
        }
        String key = dimension.keys.get(0);
        for (int end = key.indexOf('_'); end > 0; end = key.indexOf('_', end + 1)) {
            candidates.add(key.substring(0, end));
        }
        candidates.add(key);
        for (String candidate : candidates) {
            boolean clear = dimensions.stream().noneMatch(other -> other != dimension && matches(other, candidate));
            if (clear && candidate.length() <= 32 && candidate.matches("[a-z].*") && !given.contains(candidate)) {
                return candidate;
            }
        }
        return "dim" + dimension.position;
    }

    private static boolean matches(Dimension dimension, String typed) {
        return dimension.keys.stream().anyMatch(key -> key.startsWith(typed));
    }

    private static MapleStatsException wrong(String message) {
        return new MapleStatsException(MapleStatsException.SYNTAX, message);
    }

    /** The dimension an option names: by its shown name, or the start of its full name. */
    public Dimension dimension(String typed) {
        String key = key(typed);
        List<Dimension> found = new ArrayList<>();
        for (Dimension dimension : dimensions) {
            if (key.equals(dimension.option) || key.equals("dim" + dimension.position) || dimension.keys.contains(key)) {
                return dimension;
            }
            if (!key.isEmpty() && matches(dimension, key)) {
                found.add(dimension);
            }
        }
        if (found.size() == 1) {
            return found.get(0);
        }
        List<String> options = new ArrayList<>();
        if (!found.isEmpty()) {
            found.forEach(dimension -> options.add(dimension.option + "()"));
            throw wrong(Text.of("option " + typed + "() fits several dimensions; type one of ",
                    "l'option " + typed + "() convient à plusieurs dimensions ; tapez ") + String.join(", ", options));
        }
        dimensions.forEach(dimension -> options.add(dimension.option + "()"));
        throw wrong(Text.of(
                "option " + typed + "() is not a dimension of table " + number + "; its dimensions are ",
                "l'option " + typed + "() n'est pas une dimension du tableau " + number + " ; ses dimensions sont ")
                + String.join(", ", options)
                + (key.matches("start.*|end.*|since|until|date.*|year.*|period.*|time.*|debut|fin|annee")
                        ? Text.of("\nFor dates, type from(), to() or last()", "\nPour les dates, tapez from(), to() ou last()") : ""));
    }

    /** The members typed for a dimension: names, parts of names, member numbers, or _all. */
    public List<Member> pick(Dimension dimension, String text) {
        List<String> typed = text.contains("\"") ? Options.words(text) : List.of(text.trim());
        if (text.isBlank()) {
            throw wrong("option " + dimension.option + Text.of("() is empty", "() est vide"));
        }
        if (!text.contains("\"") && named(dimension, fold(text)).isEmpty()) {
            typed = numbers(text.trim());
        }

        // "100" is a number in the list, and may also be how "100 years and older" starts.
        if (typed.size() == 1 && typed.get(0).matches("[0-9]+")) {
            String number = typed.get(0);
            List<Member> either = new ArrayList<>();
            for (Member member : dimension.members) {
                if (String.valueOf(member.id).equals(number) || starts(member, number)) {
                    either.add(member);
                }
            }
            boolean listed = either.stream().anyMatch(member -> String.valueOf(member.id).equals(number)
                    && !starts(member, number));
            if (listed && either.size() == 2 && named(dimension, number).isEmpty()) {
                throw wrong(Text.of(dimension.option + "(" + number + ") is the number of one member and starts the name of"
                        + " another; type more of the name. ", dimension.option + "(" + number + ") est le numéro d'un membre et"
                        + " le début du nom d'un autre ; tapez une plus longue partie du nom. ") + choices(dimension, either));
            }
        }
        List<Member> out = new ArrayList<>();
        for (String one : typed) {
            boolean all = one.equals("_all") || one.equals("*") || Set.of("all", "tous", "toutes").contains(fold(one))
                    && dimension.members.stream().noneMatch(member -> starts(member, fold(one)));
            for (Member member : all ? dimension.members : List.of(member(dimension, one))) {
                if (!out.contains(member)) {
                    out.add(member);
                }
            }
        }
        return out;
    }

    /** "10 7" and "1/3" as member numbers, as in a numlist; any other text as it is. */
    private static List<String> numbers(String text) {
        if (!text.matches("[0-9]+(/[0-9]+)?([\\s,]+[0-9]+(/[0-9]+)?)*")) {
            return List.of(text);
        }
        List<String> out = new ArrayList<>();
        for (String part : text.split("[\\s,]+")) {
            String[] ends = part.split("/");
            if (part.length() > 12 || Long.parseLong(ends[ends.length - 1]) - Long.parseLong(ends[0]) > 5000) {
                return List.of(text);
            }
            if (Long.parseLong(ends[0]) > Long.parseLong(ends[ends.length - 1])) {
                return List.of(text);
            }
            for (long id = Long.parseLong(ends[0]); id <= Long.parseLong(ends[ends.length - 1]); id++) {
                out.add(String.valueOf(id));
            }
        }
        return out;
    }

    // The postal abbreviations, which are no part of the names: "ab" is inside Labrador.
    private static final Map<String, String> PLACES = Map.ofEntries(Map.entry("ab", "alberta"),
            Map.entry("bc", "british columbia"), Map.entry("mb", "manitoba"), Map.entry("nb", "new brunswick"),
            Map.entry("nl", "newfoundland and labrador"), Map.entry("ns", "nova scotia"),
            Map.entry("nt", "northwest territories"), Map.entry("nu", "nunavut"), Map.entry("on", "ontario"),
            Map.entry("pe", "prince edward island"), Map.entry("qc", "quebec"), Map.entry("sk", "saskatchewan"),
            Map.entry("yt", "yukon"));

    private static List<Member> named(Dimension dimension, String wanted) {
        List<Member> same = new ArrayList<>();
        for (Member member : dimension.members) {
            if (wanted.equals(fold(member.name)) || wanted.equals(fold(member.otherName))) {
                same.add(member);
            }
        }
        return same;
    }

    /** `geography("Alberta" "Ontario")` for `geography(Alberta Ontario)`, when each part names a member. */
    private static String several(Dimension dimension, String typed) {
        for (String separator : List.of("\\s*[,;]\\s*", "\\s+")) {
            String[] parts = typed.split(separator);
            boolean all = parts.length > 1;
            for (String part : parts) {
                String wanted = fold(part);
                all &= !wanted.isEmpty() && (!named(dimension, wanted).isEmpty()
                        || PLACES.containsKey(wanted) || dimension.members.stream().filter(member -> starts(member, wanted)).count() == 1);
            }
            if (all) {
                return Text.of("For several members, put quotes around each: ", "Pour plusieurs membres, mettez chacun entre guillemets : ")
                        + dimension.option + "(\"" + String.join("\" \"", parts) + "\")\n";
            }
        }
        return "";
    }

    /** An exact name first, then the number that the list shows, then a part of a name. */
    private Member member(Dimension dimension, String typed) {
        String wanted = fold(typed);
        List<Member> same = named(dimension, wanted);
        if (same.isEmpty() && PLACES.containsKey(wanted)) {
            same = named(dimension, PLACES.get(wanted));
        }
        List<Member> close = new ArrayList<>();
        for (Member member : dimension.members) {
            if (same.isEmpty() && String.valueOf(member.id).equals(wanted)) {
                return member;
            }
            if (starts(member, wanted)) {
                close.add(member);
            }
        }
        if (same.size() > 1) {
            boolean current = same.stream().anyMatch(other -> !other.ended);
            same.removeIf(member -> member.ended && current);
        }
        List<Member> found = same.isEmpty() ? close : same;
        if (found.size() == 1) {
            return found.get(0);
        }
        String option = dimension.option + "(" + typed + ")";
        throw wrong(found.isEmpty()
                ? several(dimension, typed) + Text.of(option + ": no such member. ", option + " : aucun membre de ce nom. ") + choices(dimension, dimension.members)
                : Text.of(option + " fits several members; type the whole name or its number. ",
                        option + " convient à plusieurs membres ; tapez le nom complet ou son numéro. ") + choices(dimension, found));
    }

    /** Whether a word of the name starts with the text: "seasonally" but not the "ab" of Labrador. */
    private static boolean starts(Member member, String wanted) {
        Pattern start = Pattern.compile("(^|[^a-z0-9])" + Pattern.quote(wanted));
        return start.matcher(fold(member.name)).find() || start.matcher(fold(member.otherName)).find();
    }

    static boolean contains(Member member, String words) {
        String wanted = fold(words);
        return fold(member.name).contains(wanted) || fold(member.otherName).contains(wanted);
    }

    private static String choices(Dimension dimension, List<Member> members) {
        List<String> names = new ArrayList<>();
        for (Member member : members.subList(0, Math.min(SHOWN, members.size()))) {
            names.add("\n  " + member.id + "  " + member.name);
        }
        String more = members.size() > SHOWN ? Text.of("\n  and more: see members(", "\n  et d'autres : voir members(")
                + dimension.option + ")" : "";
        return Text.of("Choose from:", "Choix :") + String.join("", names) + more
                + (members == dimension.members && members.size() <= 300 ? Text.of("\n  or _all for every one", "\n  ou _all pour tous") : "");
    }

    /**
     * The member of a dimension that was not typed: its only one, the one that all the others are
     * part of, or a first one that stands for everyone. Anything else is for the user to say.
     */
    public Member usual(Dimension dimension) {
        List<Member> tops = new ArrayList<>();
        dimension.members.stream().filter(member -> member.parent == null).forEach(tops::add);
        if (tops.size() == 1 && dimension.members.size() == dimension.count) {
            return tops.get(0);
        }
        if (!dimension.members.isEmpty() && WHOLE.matcher(dimension.members.get(0).name).matches()) {
            return dimension.members.get(0);
        }
        throw wrong(Text.of("add the option ", "ajoutez l'option ") + dimension.option + "() (" + dimension.name + "). "
                + choices(dimension, dimension.members));
    }

    /** Every combination of the members, the last dimension changing fastest. */
    public static List<List<Member>> combinations(List<List<Member>> chosen, int most) {
        long size = 1;
        for (List<Member> members : chosen) {
            size *= members.size();
            if (size > most) {
                throw wrong(Text.of("these options choose more than " + most + " series; choose fewer members, or use download",
                        "ces options choisissent plus de " + most + " séries ; choisissez moins de membres, ou utilisez download"));
            }
        }
        List<List<Member>> out = new ArrayList<>();
        out.add(new ArrayList<>());
        for (List<Member> members : chosen) {
            List<List<Member>> longer = new ArrayList<>();
            for (List<Member> start : out) {
                for (Member member : members) {
                    List<Member> next = new ArrayList<>(start);
                    next.add(member);
                    longer.add(next);
                }
            }
            out = longer;
        }
        return out;
    }

    public static String coordinate(List<Member> members) {
        List<String> ids = new ArrayList<>();
        members.forEach(member -> ids.add(String.valueOf(member.id)));
        return String.join(".", ids);
    }

    /** The positions, from 0, where the series differ. */
    public static List<Integer> varying(List<List<Member>> chosen) {
        List<Integer> out = new ArrayList<>();
        for (int i = 0; i < chosen.size(); i++) {
            if (chosen.get(i).size() > 1) {
                out.add(i);
            }
        }
        return out;
    }

    /**
     * A variable name for each series: the members that set it apart, or for a single series
     * the first member typed that is not a place.
     */
    public static List<String> names(List<List<Member>> series, List<Integer> varying, List<Integer> typed) {
        List<Integer> used = new ArrayList<>(varying);
        if (used.isEmpty()) {
            typed.stream().filter(i -> i > 0).findFirst().ifPresentOrElse(used::add, () -> used.add(0));
        }
        List<String> names = new ArrayList<>();
        for (List<Member> members : series) {
            List<String> parts = new ArrayList<>();
            used.forEach(i -> parts.add(key(members.get(i).name)));
            String name = String.join("_", parts).replaceAll("^_|_$", "");
            names.add(name.isEmpty() ? "series" : name);
        }

        // date is what vector calls the time variable.
        names.replaceAll(name -> name.equals("date") ? "date_" : name);
        return Frame.variableNames(names);
    }

    /** The first dimension typed, after the place, where all the series are the same, or -1. */
    public static int shared(List<Integer> varying, List<Integer> typed) {
        return typed.stream().filter(i -> i > 0 && !varying.contains(i)).findFirst().orElse(-1);
    }

    /** What the varying dimensions say of one series, for a dataset with one row per period. */
    public Map<String, Object> describe(List<Member> members, List<Integer> varying) {
        Map<String, Object> out = new LinkedHashMap<>();
        varying.forEach(i -> out.put(dimensions.get(i).option, members.get(i).name));
        return out;
    }
}
