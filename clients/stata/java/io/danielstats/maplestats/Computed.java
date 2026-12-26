package io.danielstats.maplestats;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.TreeMap;

/**
 * Puts the values computed for transform() and frequency() in place of the published ones.
 *
 * <p>The server returns both. The published levels stay under `observations`, which would
 * otherwise be the rows, so a yearly change would load as its level.
 */
public final class Computed {
    /** How the values were computed, and what the computation left out. */
    public final List<String> notes;

    private final Set<String> found = new LinkedHashSet<>();

    public Computed(Object payload) {
        replace(payload);
        notes = new ArrayList<>(found);
    }

    private void replace(Object node) {
        Json.array(node).forEach(this::replace);
        Map<String, Object> fields = Json.object(node);
        List<Object> published = Json.array(fields.get("observations"));
        Map<String, Object> transformed = Json.object(fields.get("transformed"));
        if (transformed.isEmpty() || published.isEmpty()) {
            fields.forEach((name, value) -> {
                if (value instanceof List || value instanceof Map) {
                    replace(value);
                }
            });
            return;
        }
        String time = Shape.TIME.stream()
                .filter(Json.object(published.get(0))::containsKey).findFirst().orElse("ref_date");
        fields.put("observations", transformed.containsKey("points")
                ? oneSeries(fields, transformed, published, time) : namedSeries(fields, transformed, time));
        fields.remove("transformed");
    }

    private void note(String series, Map<String, Object> computed) {
        String prefix = series.isEmpty() ? "" : series + ": ";
        found.add(prefix + Json.text(computed.get("formula")));
        Json.array(computed.get("notes")).forEach(note -> found.add(prefix + Json.text(note)));
    }

    /** The formula, or null when the values are the published ones. */
    private static String how(Map<String, Object> computed) {
        boolean published = "level".equals(computed.get("transform")) && (computed.get("aggregation") == null
                || Objects.equals(computed.get("periods_per_year"), computed.get("source_periods_per_year")));
        return published ? null
                : Json.text(computed.get("formula")).replaceFirst("^(Computed by|Calculé par) MapleStats ?: ", "");
    }

    /** "Persons in thousands, in thousands" names its scale twice. */
    private static String unit(Map<String, Object> computed) {
        return Json.text(computed.get("unit")).replaceFirst("(?i)^(.*\\b(?:in|en) (.+)), (?:in|en) \\2$", "$1");
    }

    /** The transform, for a label: "" when the values are levels. */
    private static String transform(Map<String, Object> computed) {
        String name = Json.text(computed.get("transform"));
        return name.equals("level") ? "" : name;
    }

    private List<Object> oneSeries(
            Map<String, Object> fields, Map<String, Object> computed, List<Object> published, String time) {
        String name = fields.containsKey("vector_id") ? "v" + Json.text(fields.get("vector_id")) : "";
        note(name, computed);
        Shape.cautions(name, published, time).forEach(flag -> found.add(
                Text.of("Quality flag on the published values, ", "Indicateur de qualité des valeurs publiées, ") + flag));

        // The computed unit names its scale: "Persons, in thousands".
        Map<String, Object> context = Json.object(fields.get("context"));
        if (!context.isEmpty()) {
            context.put("unit", unit(computed));
            context.put("transform", transform(computed));
            context.put("frequency", computed.get("frequency"));
            context.put("computed", how(computed));
            context.remove("scale");
        }
        List<Object> rows = new ArrayList<>();
        for (Object item : Json.array(computed.get("points"))) {
            Map<String, Object> point = Json.object(item);
            Map<String, Object> row = new LinkedHashMap<>();
            row.put(time, point.get("ref_date"));
            row.put("value", point.get("value"));
            if (!"level".equals(computed.get("transform"))) {
                row.put("level", point.get("level"));
            }
            rows.add(row);
        }
        return rows;
    }

    private List<Object> namedSeries(Map<String, Object> fields, Map<String, Object> transformed, String time) {
        TreeMap<String, Map<String, Object>> dates = new TreeMap<>();
        transformed.forEach((name, value) -> {
            Map<String, Object> computed = Json.object(value);
            note(name, computed);
            Map<String, Object> about = Json.object(Json.object(fields.get("series")).get(name));
            if (!about.isEmpty()) {
                about.put("unit", unit(computed));
                about.put("transform", transform(computed));
                about.put("frequency", computed.get("frequency"));
                about.put("computed", how(computed));
            }
            for (Object item : Json.array(computed.get("points"))) {
                Map<String, Object> point = Json.object(item);
                Map<String, Object> row = dates.computeIfAbsent(Json.text(point.get("ref_date")), date -> {
                    Map<String, Object> fresh = new LinkedHashMap<>();
                    fresh.put(time, date);
                    fresh.put("values", new LinkedHashMap<String, Object>());
                    return fresh;
                });
                Json.object(row.get("values")).put(name, point.get("value"));
            }
        });
        return new ArrayList<>(dates.values());
    }
}
