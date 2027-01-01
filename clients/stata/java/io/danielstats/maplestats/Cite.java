package io.danielstats.maplestats;

import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** The sources of the data in memory, as text or BibTeX. */
public final class Cite {
    private static final Pattern DATE = Pattern.compile("\\b((?:19|20)\\d{2})-\\d{2}-\\d{2}\\b");
    private static final Pattern BANK = Pattern.compile("^(?:Bank of Canada|Banque du Canada)\\. (.*?)\\. https?://");
    private static final Pattern VECTOR = Pattern.compile("\\bv(\\d+)\\b");

    private static final Pattern NAMED = Pattern.compile("^(.*Tabl(?:e|eau) (\\d{2}-\\d{2}-\\d{4})\\b.*?) (?:Vector|Vecteur) (v\\d+)\\.(.*)$");

    // More vectors of one table than this share a citation, which names up to MOST_NAMED of them.
    private static final int APART = 3;
    private static final int MOST_NAMED = 10;

    private Cite() {}

    /** "Bank of Canada. USD/CAD (FXUSDCAD). https..." for the Bank's results, which carry no citation. */
    public static List<String> named(Object payload, List<String> citations) {
        Map<String, Object> series = Json.object(Json.object(payload).get("series"));
        if (series.isEmpty() || citations.size() != 1 || !"boc".equals(Tidy.provenance(payload).get("source"))) {
            return citations;
        }
        List<String> names = new ArrayList<>();
        series.forEach((name, about) -> {
            String label = Json.text(Json.object(about).get("label")).trim();
            names.add(label.isEmpty() || label.equals(name) ? name : label + " (" + name + ")");
        });
        return List.of(citations.get(0).replaceFirst("^Source ?: boc\\.",
                Matcher.quoteReplacement(Text.of("Bank of Canada. ", "Banque du Canada. ") + String.join("; ", names) + ".")));
    }

    /** The sources to cite: many vectors of one table's release are one source. */
    public static List<Object> grouped(List<Object> sources) {
        Map<Object, List<Map<String, Object>>> groups = new LinkedHashMap<>();
        for (Object item : sources) {
            Map<String, Object> source = Json.object(item);
            Matcher named = NAMED.matcher(Json.text(source.get("citation")));
            Object key = named.matches() ? List.of(named.group(1), named.group(4), Json.text(source.get("read"))) : source;
            groups.computeIfAbsent(key, fresh -> new ArrayList<>()).add(source);
        }
        List<Object> out = new ArrayList<>();
        for (List<Map<String, Object>> group : groups.values()) {
            if (group.size() <= APART) {
                out.addAll(group);
                continue;
            }
            List<String> vectors = new ArrayList<>();
            Matcher named = null;
            for (Map<String, Object> source : group) {
                named = NAMED.matcher(Json.text(source.get("citation")));
                named.matches();
                vectors.add(named.group(3));
            }
            Map<String, Object> one = new LinkedHashMap<>(group.get(0));
            String which = vectors.size() > MOST_NAMED ? vectors.size() + Text.of(" vectors", " vecteurs")
                    : Text.of("Vectors ", "Vecteurs ") + String.join(", ", vectors);
            one.put("citation", named.group(1) + " " + which + "." + named.group(4));
            one.put("key", "statcan_" + named.group(2).replace("-", ""));
            out.add(one);
        }
        return out;
    }

    /** One source per citation: the citation, a web address, the tool and the day it was read. */
    public static List<Object> sources(String tool, Object payload, List<String> citations) {
        Map<String, Object> provenance = Tidy.provenance(payload);
        Map<String, String> pages = new LinkedHashMap<>();
        pages(payload, pages);
        String day = day(Json.text(provenance.get("queried_at")));
        List<Object> out = new ArrayList<>();
        for (String citation : citations) {
            Map<String, Object> source = new LinkedHashMap<>();
            source.put("citation", citation);

            // CMHC's export address only answers a form: a reader needs the portal's page.
            source.put("url", pages.getOrDefault(citation,
                    Json.text(provenance.get("url")).replaceFirst("TableMapChart/ExportTable$", "")));
            source.put("source", Json.text(provenance.get("source")));
            source.put("tool", tool);
            source.put("read", day);
            out.add(source);
        }
        return out;
    }

    /** The day it was here at that instant: the server's clock is UTC, already on the next day in the evening. */
    private static String day(String instant) {
        try {
            return OffsetDateTime.parse(instant).atZoneSameInstant(ZoneId.systemDefault()).toLocalDate().toString();
        } catch (DateTimeParseException error) {
            return instant.split("T")[0];
        }
    }

    /** The page of each citation's table, where the result gives one. */
    private static void pages(Object node, Map<String, String> pages) {
        Map<String, Object> fields = Json.object(node);
        if (fields.get("citation") instanceof String && fields.get("table_url") instanceof String) {
            pages.putIfAbsent((String) fields.get("citation"), (String) fields.get("table_url"));
        }
        fields.values().forEach(value -> pages(value, pages));
        Json.array(node).forEach(value -> pages(value, pages));
    }

    /** Both lists, each citation once. */
    public static List<Object> join(List<Object> before, List<Object> after) {
        Map<Object, Object> out = new LinkedHashMap<>();
        before.forEach(source -> out.putIfAbsent(Json.object(source).get("citation"), source));
        after.forEach(source -> out.putIfAbsent(Json.object(source).get("citation"), source));
        return new ArrayList<>(out.values());
    }

    public static String text(List<Object> sources) {
        StringBuilder out = new StringBuilder();
        for (Object item : sources) {
            Map<String, Object> source = Json.object(item);
            String citation = Json.text(source.get("citation"));
            String url = Json.text(source.get("url"));
            out.append(citation);
            if (!url.isEmpty() && !citation.contains(url)) {
                out.append(' ').append(url).append(Text.of(" (read ", " (consulté le "))
                        .append(source.get("read")).append(").");
            }
            out.append('\n');
        }
        return out.toString();
    }

    public static String bibtex(List<Object> sources) {
        StringBuilder out = new StringBuilder();
        Set<String> keys = new LinkedHashSet<>();
        for (Object item : sources) {
            Map<String, Object> source = Json.object(item);
            String citation = Json.text(source.get("citation"));
            String read = Json.text(source.get("read"));
            Matcher statcan = Pattern.compile("^(Statistics Canada|Statistique Canada)\\. (.*?)\\.?$").matcher(citation);
            boolean known = statcan.matches();
            String author = known ? statcan.group(1)
                    : Json.text(source.get("source")).equals("boc") ? Text.of("Bank of Canada", "Banque du Canada") : "";
            Matcher bank = BANK.matcher(citation);
            String title = known ? statcan.group(2) : bank.find() ? bank.group(1)
                    : citation.startsWith("Source")
                            ? Text.of("Data read with ", "Données lues avec ") + source.get("tool") : citation;
            // A web address may hold the dates of the call, which are not the release's.
            Matcher dated = DATE.matcher(citation.replaceAll("https?://\\S+", ""));
            String year = dated.find() ? dated.group(1) : read.split("-")[0];
            Matcher vector = VECTOR.matcher(citation);
            String base = known && vector.find() ? "statcan_v" + vector.group(1) : Json.text(source.get("tool"));
            if (source.get("key") != null) {
                base = Json.text(source.get("key"));
            }
            String key = base;
            for (int number = 2; !keys.add(key); number++) {
                key = base + "_" + number;
            }
            out.append("@misc{").append(key).append(",\n");
            if (!author.isEmpty()) {
                out.append("  author = {{").append(escape(author)).append("}},\n");
            }
            out.append("  title = {{").append(escape(title)).append("}},\n");
            if (!year.isEmpty()) {
                out.append("  year = {").append(year).append("},\n");
            }
            if (!Json.text(source.get("url")).isEmpty()) {
                out.append("  url = {").append(source.get("url")).append("},\n");
            }
            out.append("  note = {").append(Text.of("Read ", "Consulté le ")).append(read).append("}\n}\n\n");
        }
        return out.toString();
    }

    private static String escape(String text) {
        return text.replaceAll("[{}\\\\]", "").replaceAll("([&%$#_])", "\\\\$1");
    }
}
