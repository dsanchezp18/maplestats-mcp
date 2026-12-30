package io.danielstats.maplestats;

import java.text.Normalizer;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;

/**
 * Turns a tool result into rows, as clients/python/src/maplestats/tidy.py does.
 *
 * <p>A line-for-line port of that file; keep the two in step (test/test_client.py compares
 * them on every recorded response).
 */
public final class Tidy {
    private static final Pattern NOTE = Pattern.compile("shared_notes\\[(\\d+)\\]");

    /** The rows a result holds and the fields beside them. */
    public static final class Rows {
        public final List<Map<String, Object>> rows = new ArrayList<>();
        public final Map<String, Object> leftOut = new LinkedHashMap<>();
    }

    private Tidy() {}

    /** The payload with each "shared_notes[i]" replaced by the note it points to. */
    public static Object resolveSharedNotes(Object payload) {
        Object notes = Json.object(payload).get("shared_notes");
        if (!(notes instanceof List)) {
            return payload;
        }
        Map<String, Object> kept = new LinkedHashMap<>(Json.object(payload));
        kept.remove("shared_notes");
        return swap(kept, Json.array(notes));
    }

    private static Object swap(Object node, List<Object> notes) {
        if (node instanceof String) {
            Matcher found = NOTE.matcher((String) node);
            if (found.matches() && found.group(1).length() < 9) {
                int index = Integer.parseInt(found.group(1));
                return index < notes.size() ? notes.get(index) : node;
            }
            return node;
        }
        if (node instanceof List) {
            List<Object> out = new ArrayList<>();
            Json.array(node).forEach(item -> out.add(swap(item, notes)));
            return out;
        }
        if (node instanceof Map) {
            Map<String, Object> out = new LinkedHashMap<>();
            Json.object(node).forEach((key, item) -> out.put(key, swap(item, notes)));
            return out;
        }
        return node;
    }

    private static boolean isRecords(Object node) {
        return node instanceof List
                && !Json.array(node).isEmpty()
                && Json.array(node).stream().allMatch(item -> item instanceof Map);
    }

    /** Fields that describe the result or what it lacks, never its rows. */
    private static final Set<String> ASIDE = Set.of("provenance", "context", "failed");

    /**
     * A copy in which rows given as lists under "columns" are objects with those names.
     *
     * @param tables receives each such list of rows, empty ones included
     */
    private static Object named(Object node, int depth, List<List<Object>> tables) {
        if (!(node instanceof Map) || depth == 0) {
            return node;
        }
        Map<String, Object> out = new LinkedHashMap<>();
        Json.object(node).forEach((key, value) ->
                out.put(key, ASIDE.contains(key) ? value : named(value, depth - 1, tables)));
        List<Object> columns = headings(out);
        List<Object> rows = Json.array(out.get("rows"));
        if (columns.isEmpty() || !(out.get("rows") instanceof List)
                || !columns.stream().allMatch(column -> column instanceof String)
                || !rows.stream().allMatch(row -> row instanceof List && Json.array(row).size() == columns.size())) {
            return out;
        }
        List<String> names = new ArrayList<>();
        for (Object column : columns) {
            String name = (String) column;
            for (int suffix = 2; names.contains(name); suffix++) {
                name = column + "_" + suffix;
            }
            names.add(name);
        }
        List<Object> records = new ArrayList<>();
        for (Object row : rows) {
            Map<String, Object> record = new LinkedHashMap<>();
            for (int i = 0; i < names.size(); i++) {
                record.put(names.get(i), Json.array(row).get(i));
            }
            records.add(record);
        }
        tables.add(records);
        out.put("rows", records);
        out.remove("columns");
        return out;
    }

    /** The first of the longest lists of objects, four levels deep. */
    private static List<Object> longestRecords(Object payload) {
        List<Object> best = null;
        List<Object> frontier = new ArrayList<>();
        frontier.add(payload);
        for (int level = 0; level < 4; level++) {
            List<Object> next = new ArrayList<>();
            for (Object node : frontier) {
                if (isRecords(node)) {
                    List<Object> found = Json.array(node);
                    best = best == null || found.size() > best.size() ? found : best;
                } else {
                    Json.object(node).forEach((key, value) -> {
                        if (!ASIDE.contains(key)) {
                            next.add(value);
                        }
                    });
                }
            }
            frontier = next;
        }
        return best;
    }

    /** The fields that say how many rows a call matched, however many it returned. */
    private static final List<String> TOTALS = List.of("total_matched", "total_matches", "total_matching",
            "rows_matched", "matching_rows", "records_matched", "number_matched", "matched_count",
            "reports_matched", "total_rows",
            "total_count", "total_records", "total_candidates", "total");
    static final List<String> RETURNED = List.of("returned_count", "returned", "rows_returned",
            "records_returned", "number_returned", "row_count", "count");
    private static final List<String> CUT = List.of("truncated", "has_more", "more_groups", "more_hits",
            "exceeded_transfer_limit");

    /** Whether the result says that the source has more rows. */
    public static boolean cut(Object payload) {
        Map<String, Object> fields = Json.object(payload);
        return CUT.stream().anyMatch(name -> Boolean.TRUE.equals(fields.get(name)));
    }

    /**
     * The warning that the server stopped before the end of the source or that a period asked
     * for is not published, or null: what is missing is not in its counts.
     */
    public static String unread(Object payload) {
        Map<String, Object> fields = Json.object(payload);
        if (Stream.of("complete", "scan_complete").noneMatch(name -> Boolean.FALSE.equals(fields.get(name)))) {
            return null;
        }
        String coverage = Json.text(provenance(payload).get("coverage"));
        return Text.of("The result does not cover all that was asked for.",
                "Le résultat ne couvre pas tout ce qui a été demandé.")
                + (coverage.isEmpty() ? "" : " " + coverage);
    }

    /** The error for a result without rows, with its limits: they can say which option is missing. */
    public static MapleStatsException nothingFound(String tool, Object payload) {
        String limits = Client.forPeople(Json.text(provenance(payload).get("limits")));
        return new MapleStatsException(2000, Text.of("no observations: " + tool + " found nothing for these options",
                "aucune observation : " + tool + " n'a rien trouvé pour ces options")
                + (limits.isEmpty() ? "" : Text.of(". Limits: ", ". Limites : ") + limits));
    }

    /** Marks a result as whole, once the rows it left out have been read. */
    static void setWhole(Object payload) {
        Map<String, Object> fields = Json.object(payload);
        CUT.forEach(name -> fields.computeIfPresent(name, (flag, value) -> false));
    }

    /** Whether the result says that it holds every row that matches, or how many do. */
    public static boolean complete(Object payload) {
        Map<String, Object> fields = Json.object(payload);
        return TOTALS.stream().anyMatch(name -> fields.get(name) instanceof Long)
                || CUT.stream().anyMatch(name -> Boolean.FALSE.equals(fields.get(name)))
                        && !cut(payload);
    }

    /**
     * The names tools give the list that is the data, whatever describes it beside it (its
     * columns, flags, files or series), best first.
     */
    private static final List<String> TABLES = List.of("rows", "records", "observations", "ranked", "awards",
            "projects", "occurrences", "candidates", "groups", "averages");

    /**
     * The list the result names as its data, else its longest list of objects, or null.
     *
     * <p>Until 2026-12-25 a short result lost to the longer list that describes it: two rows of a
     * dataset came back as its twelve column descriptions. A named list that is empty means that
     * nothing was found.
     */
    private static List<Object> mainList(Object payload) {
        Map<String, Object> fields = Json.object(payload);
        for (String name : TABLES) {
            if (isRecords(fields.get(name))) {
                return Json.array(fields.get(name));
            }
        }
        for (String name : TABLES.subList(0, isRecords(fields.get("series")) ? 2 : 3)) {
            if (fields.get(name) instanceof List && Json.array(fields.get(name)).isEmpty()) {
                return new ArrayList<>();
            }
        }
        return longestRecords(payload);
    }

    /**
     * Whether every series of the result came back without a single observation, or a search
     * came back with no list of rows and a count of zero: its counts are not a row.
     */
    public static boolean nothing(Object result) {
        Object payload = unwrapped(result);
        List<Object> main = mainList(payload);
        if (main == null) {
            Map<String, Object> fields = Json.object(payload);
            return fields.values().stream().anyMatch(value -> value instanceof List && Json.array(value).isEmpty())
                    && Stream.concat(RETURNED.stream(), TOTALS.stream())
                            .anyMatch(name -> Long.valueOf(0).equals(fields.get(name)));
        }
        return !main.isEmpty() && main.stream().map(item -> Json.object(item).get("observations"))
                .allMatch(inner -> inner instanceof List && Json.array(inner).isEmpty());
    }

    /** A sheet's column names: "columns", "header" or the last of "header_rows". */
    private static List<Object> headings(Map<String, Object> node) {
        List<Object> above = Json.array(node.get("header_rows"));
        List<Object> header = !Json.array(node.get("header")).isEmpty() || above.isEmpty()
                ? Json.array(node.get("header")) : Json.array(above.get(above.size() - 1));
        List<Object> rows = Json.array(node.get("rows"));
        if (node.get("columns") != null || header.isEmpty() || !rows.stream().allMatch(row -> row instanceof List)) {
            return Json.array(node.get("columns"));
        }
        int width = Math.max(header.size(), rows.stream().mapToInt(row -> Json.array(row).size()).max().orElse(0));
        List<Object> names = new ArrayList<>();
        for (int i = 0; i < width; i++) {
            String name = i < header.size() ? Json.text(header.get(i)) : "";
            names.add(name.isEmpty() ? "column_" + (i + 1) : name);
        }

        // A short row is filled with blanks.
        List<Object> filled = new ArrayList<>();
        for (Object row : rows) {
            List<Object> cells = new ArrayList<>(Json.array(row));
            while (cells.size() < width) {
                cells.add(null);
            }
            filled.add(cells);
        }
        node.put("rows", filled);
        node.remove("header");
        node.remove("header_rows");
        return names;
    }

    /** Inner lists that are the data of their parent: a repeated parent is what is wanted. */
    private static final Set<String> DATA = Set.of("observations", "values", "points", "data", "rows", "series");

    /** The warning that a figure of the outer objects is on several rows, or null. */
    public static String repeated(Object result) {
        List<List<Object>> tables = new ArrayList<>();
        Object payload = named(unwrapped(result), 3, tables);
        List<Object> best = tables.isEmpty() ? mainList(payload) : null;
        String key = best == null ? null : innerKey(best);
        if (key == null || DATA.contains(key)) {
            return null;
        }
        Set<String> figures = new LinkedHashSet<>();
        for (Object row : best) {
            Map<String, Object> fields = Json.object(row);
            if (isRecords(fields.get(key)) && Json.array(fields.get(key)).size() > 1) {
                fields.forEach((name, value) -> {
                    if (value instanceof Number) {
                        figures.add(name);
                    }
                });
            }
        }
        if (figures.isEmpty()) {
            return null;
        }
        String shown = String.join(", ", new ArrayList<>(figures).subList(0, Math.min(3, figures.size())));
        return Text.of("Each of the " + best.size() + " items has one row per entry of its " + key
                        + ", so its own figures (" + shown + ") repeat: keep one row per item before a sum.",
                "Chacun des " + best.size() + " éléments a une ligne par entrée de " + key
                        + " : ses propres chiffres (" + shown
                        + ") se répètent. Gardez une ligne par élément avant une somme.");
    }

    /** Each distinct note the server writes on a series (context.notes). */
    public static List<String> contextNotes(Object payload) {
        Set<String> found = new LinkedHashSet<>();
        ArrayDeque<Object> queue = new ArrayDeque<>();
        queue.add(payload);
        while (!queue.isEmpty()) {
            Object node = queue.remove();
            for (Object note : Json.array(Json.object(Json.object(node).get("context")).get("notes"))) {
                found.add(Json.text(note));
            }
            for (Object item : node instanceof List ? Json.array(node) : Json.object(node).values()) {
                if (item instanceof Map || item instanceof List) {
                    queue.add(item);
                }
            }
        }
        return new ArrayList<>(found);
    }

    /** The rows a result lists, to which the ones of its next pages can be added, or null. */
    public static List<Object> listed(Object payload) {
        Object whole = unwrapped(payload);
        List<Object> rows = Json.array(Json.object(whole).get("rows"));

        // A sheet's or a query's rows are lists of cells, not objects.
        boolean cells = !rows.isEmpty() && rows.stream().allMatch(row -> row instanceof List);
        return cells ? rows : mainList(whole);
    }

    /** How many rows a call matched when it returned only some of them, else 0. */
    public static long matched(Object payload) {
        Map<String, Object> fields = Json.object(payload);
        List<Object> rows = listed(payload);
        if (rows == null) {
            return 0;
        }
        for (String name : RETURNED) {
            if (fields.get(name) instanceof Long && (Long) fields.get(name) != rows.size()) {
                return 0;  // It counts something else than these rows.
            }
        }
        for (String name : TOTALS) {
            if (fields.get(name) instanceof Long) {
                long total = (Long) fields.get(name);
                return total > rows.size() ? total : 0;
            }
        }
        return 0;
    }

    /** A scalar as Python's str() writes it, which is what the other clients join. */
    private static String scalar(Object value) {
        if (value instanceof Boolean) {
            return (Boolean) value ? "True" : "False";
        }
        return Json.text(value);
    }

    private static void flatten(Map<String, Object> record, String prefix, Map<String, Object> flat) {
        record.forEach((key, value) -> {
            if (key.equals("provenance")) {
                return;
            }
            String name = prefix + key;
            if (value instanceof Map) {
                flatten(Json.object(value), name + ".", flat);
            } else if (value instanceof List) {
                List<Object> items = Json.array(value);
                boolean nested = items.stream().anyMatch(v -> v instanceof Map || v instanceof List);
                List<String> parts = new ArrayList<>();
                items.forEach(item -> parts.add(scalar(item)));
                flat.put(name, nested ? Json.write(value) : String.join("; ", parts));
            } else {
                flat.put(name, value);
            }
        });
    }

    private static boolean holds(Object node, List<Object> best) {
        if (node == best) {
            return true;
        }
        return Json.object(node).entrySet().stream()
                .anyMatch(e -> !e.getKey().equals("provenance") && holds(e.getValue(), best));
    }

    private static void leftOut(Object node, List<Object> best, String prefix, Map<String, Object> left) {
        Json.object(node).forEach((key, value) -> {
            String name = prefix + key;
            if (key.equals("provenance") || value == best) {
                return;
            }
            if (value instanceof Map && holds(value, best)) {
                leftOut(value, best, name + ".", left);
            } else if (value instanceof Map) {
                left.put(name, "[object]");
            } else if (value instanceof List) {
                left.put(name, key.equals("failed") ? value : "[list]");
            } else {
                left.put(name, value);
            }
        });
    }

    private static Object unwrapped(Object payload) {
        Map<String, Object> fields = Json.object(payload);
        if (fields.get("result") instanceof List) {
            return fields.get("result");
        }
        List<Object> cells = Json.array(fields.get("cells"));
        if (cells.isEmpty() || !(fields.get("rows") instanceof List) || !Json.array(fields.get("rows")).isEmpty()
                || !cells.stream().allMatch(row -> row instanceof List)) {
            return payload;
        }

        // A static ISQ table: its lines are "cells", and none of them is the heading.
        Map<String, Object> sheet = new LinkedHashMap<>(fields);
        sheet.keySet().removeAll(Set.of("cells", "columns"));
        sheet.put("rows", cells);
        sheet.put("header", List.of(""));
        return sheet;
    }

    /**
     * The table a result holds: a query's rows when there are any, else its largest list of objects.
     *
     * <p>When each object holds its own list of objects (a series and its observations), every
     * inner object is one row carrying the outer object's other fields.
     */
    public static Rows rows(Object result) {
        Rows out = new Rows();
        List<List<Object>> tables = new ArrayList<>();
        Object payload = named(unwrapped(result), 3, tables);

        // A query may return fewer rows than the series it read, or none.
        List<Object> best = tables.isEmpty() ? mainList(payload) : null;
        for (List<Object> table : tables) {
            best = best == null || table.size() > best.size() ? table : best;
        }
        if (best == null && isRecords(Json.object(payload).get("failed"))) {
            leftOut(payload, new ArrayList<>(), "", out.leftOut);
            return out;
        }
        if (best == null) {
            Map<String, Object> single = new LinkedHashMap<>(Json.object(payload));
            single.remove("provenance");
            if (!single.isEmpty()) {
                Map<String, Object> flat = new LinkedHashMap<>();
                flatten(single, "", flat);
                out.rows.add(flat);
            }
            return out;
        }
        leftOut(payload, best, "", out.leftOut);

        String childKey = innerKey(best);
        List<Map<String, Object>> outers = new ArrayList<>();
        Set<String> taken = new LinkedHashSet<>();
        for (Object parent : best) {
            Map<String, Object> outer = new LinkedHashMap<>(Json.object(parent));
            if (childKey != null) {
                outer.remove(childKey);
            }
            Map<String, Object> flat = new LinkedHashMap<>();
            flatten(outer, "", flat);
            outers.add(flat);
            taken.addAll(flat.keySet());
        }
        for (int i = 0; i < best.size(); i++) {
            Map<String, Object> flat = outers.get(i);
            Object children = childKey == null ? null : Json.object(best.get(i)).get(childKey);
            if (!isRecords(children)) {
                out.rows.add(flat);  // A series without observations stays visible.
                continue;
            }
            for (Object child : Json.array(children)) {
                Map<String, Object> row = new LinkedHashMap<>(flat);
                Map<String, Object> inner = new LinkedHashMap<>();
                flatten(Json.object(child), "", inner);

                // An inner field that shares an outer field's name is told apart by its list.
                inner.forEach((name, value) -> row.put(taken.contains(name) ? childKey + "." + name : name, value));
                out.rows.add(row);
            }
        }
        return out;
    }

    /** The field whose lists of objects hold the most rows over all the parents, or null. */
    private static String innerKey(List<Object> best) {
        Map<String, Integer> sizes = new LinkedHashMap<>();
        for (Object parent : best) {
            Json.object(parent).forEach((key, value) -> {
                if (isRecords(value)) {
                    sizes.merge(key, Json.array(value).size(), Integer::sum);
                }
            });
        }
        String most = null;
        for (String key : sizes.keySet()) {
            most = most == null || sizes.get(key) > sizes.get(most) ? key : most;
        }
        return most;
    }

    private static String cleanName(String name) {
        String plain = Normalizer.normalize(name, Normalizer.Form.NFKD).replaceAll("[^\\x00-\\x7F]", "");
        String split = plain.replaceAll("([a-z0-9])([A-Z])", "$1_$2").toLowerCase(Locale.ROOT);
        String clean = split.replaceAll("[^0-9a-z]+", "_").replaceAll("^_+|_+$", "");
        return clean.isEmpty() ? "x" : clean;
    }

    /** snake_case ASCII names, with names that clean alike numbered. */
    public static List<String> cleanNames(Iterable<String> names) {
        Set<String> taken = new LinkedHashSet<>();
        for (String name : names) {
            String clean = cleanName(name);
            String candidate = clean;
            for (int suffix = 2; !taken.add(candidate); suffix++) {
                candidate = clean + "_" + suffix;
            }
        }
        return new ArrayList<>(taken);
    }

    /** The result's provenance, or its first item's for a list result. */
    public static Map<String, Object> provenance(Object result) {
        Object payload = unwrapped(result);
        List<Object> items = Json.array(payload);
        Object holder = items.isEmpty() ? payload : items.get(0);
        return Json.object(Json.object(holder).get("provenance"));
    }

    /** Each distinct citation in the result, else one built from the provenance. */
    public static List<String> citations(Object payload) {
        Set<String> found = new LinkedHashSet<>();

        // A deque takes no nulls, and a null holds no citation.
        ArrayDeque<Object> queue = new ArrayDeque<>();
        queue.add(payload);
        while (!queue.isEmpty()) {
            Object node = queue.remove();
            Object citation = Json.object(node).get("citation");
            if (citation instanceof String) {
                found.add((String) citation);
            }
            for (Object item : node instanceof List ? Json.array(node) : Json.object(node).values()) {
                if (item instanceof Map || item instanceof List) {
                    queue.add(item);
                }
            }
        }
        Map<String, Object> source = provenance(payload);
        if (found.isEmpty() && !source.isEmpty()) {
            StringBuilder built = new StringBuilder(Text.of("Source: ", "Source : "));
            built.append(source.getOrDefault("source", "unknown")).append('.');
            if (!Json.text(source.get("url")).isEmpty()) {
                built.append(' ').append(source.get("url"));
            }
            if (!Json.text(source.get("queried_at")).isEmpty()) {
                built.append(Text.of(" (queried ", " (consulté le ")).append(source.get("queried_at")).append(')');
            }
            found.add(built.toString());
        }
        return new ArrayList<>(found);
    }
}
