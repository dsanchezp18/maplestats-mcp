package io.danielstats.maplestats;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;

/**
 * The tools that the package answers itself, from the publisher's own service and not from a
 * MapleStats server. Each gives what the server's tool of the same name gives, so that all that
 * reads a result works alike; rules.json holds the texts both share.
 */
final class Direct {
    private static final Map<String, Object> RULES = rules();

    // The package's tests answer for the publishers from a server of their own.
    private static final boolean OFF = "off".equals(System.getenv("MAPLESTATS_DIRECT"));

    private final Publisher statcan;
    private final Publisher bank;
    private final Publisher housing;

    Direct(Client client) {

        // As the server does: below the 25 requests a second that Statistics Canada allows one address.
        this.statcan = new Publisher(client, "Statistics Canada", "Statistique Canada", 20, 20);
        this.bank = new Publisher(client, "The Bank of Canada", "La Banque du Canada", 10, 10);
        this.housing = new Publisher(client, "CMHC", "La SCHL", 2, 5);
    }

    private static Map<String, Object> rules() {
        try (InputStream in = Direct.class.getResourceAsStream("/rules.json")) {
            return Json.object(Json.parse(new String(in.readAllBytes(), StandardCharsets.UTF_8)));
        } catch (IOException error) {
            throw new UncheckedIOException(error);
        }
    }

    /** One of the sets of texts in rules.json. */
    Map<String, Object> rule(String name) {
        return Json.object(RULES.get(name));
    }

    /** What the server's search says of a tool that is answered here, or null. */
    Map<String, Object> listing(String tool) {
        Object listing = OFF ? null : Json.object(RULES.get("tools")).get(tool);
        return listing == null ? null : Json.object(listing);
    }

    /** Whether a call is answered here; the names of a table's members are looked up by the server. */
    boolean handles(String tool, Map<String, Object> arguments) {
        return listing(tool) != null && (!tool.equals("wds_get_data_from_cube_coord")
                || List.of("members", "start_period", "end_period").stream().allMatch(name -> arguments.get(name) == null));
    }

    Map<String, Object> run(String tool, Map<String, Object> arguments) {
        Words w = new Words("fr".equals(arguments.get("lang")));
        try {
            check(tool, arguments, w);
            Map<String, Object> result = answer(tool, arguments, w);
            addCaveats(tool, result, w);
            return result;
        } catch (MapleStatsException error) {
            if (error.rc != MapleStatsException.TOOL) {
                throw error;
            }
            throw advised(tool, arguments, error, w);
        }
    }

    private Map<String, Object> answer(String tool, Map<String, Object> arguments, Words w) {
        switch (tool) {
            case "wds_get_cube_metadata":
                return new Wds(statcan, this, w).metadata(arguments);
            case "wds_get_data_from_cube_coord":
                return new Wds(statcan, this, w).coordinateData(arguments);
            case "wds_get_data_from_vectors":
                return new Wds(statcan, this, w).vectorData(arguments);
            case "wds_get_data_by_reference_period_range":
                return new Wds(statcan, this, w).rangeData(arguments);
            case "boc_get_observations":
                return new Valet(bank, this, w).observations(arguments);
            case "boc_get_group_observations":
                return new Valet(bank, this, w).group(arguments);
            case "cmhc_get_table_data":
                return new Cmhc(housing, this, w).tableData(arguments);
            case "cmhc_get_table_options":
                return new Cmhc(housing, this, w).tableOptions(arguments);
            case "cmhc_list_categories":
                return new Cmhc(housing, this, w).listCategories(arguments);
            case "cmhc_list_provinces":
                return new Cmhc(housing, this, w).listProvinces();
            case "cmhc_list_metropolitan_areas":
                return new Cmhc(housing, this, w).listAreas(arguments);
            case "cmhc_get_methodology":
                return new Cmhc(housing, this, w).methodology(arguments);
            default:
                throw new IllegalArgumentException(tool);
        }
    }

    /** What to do about each kind of error, in Stata's words: the server's speak to an AI agent. */
    private static String hint(String code, String tool, Words w) {
        switch (code) {
            case Words.INVALID:
                return w.say("See: maplestats describe " + tool, "Voir : maplestats describe " + tool);
            case Words.NOT_FOUND:
                return tool.startsWith("cmhc_") ? "" : w.say("To look for data by name, type maplestats find and its words.",
                        "Pour chercher des données par leur nom, tapez maplestats find et ses mots.");
            case Words.LOCKED:
                return "";
            default:
                return w.say("Try again in a minute; if it still fails, the publisher's service may be down.",
                        "Réessayez dans une minute ; si l'échec persiste, le service de l'éditeur est peut-être en panne.");
        }
    }

    /** The error with what to do about it, unless it says so itself. */
    private static MapleStatsException advised(
            String tool, Map<String, Object> arguments, MapleStatsException error, Words w) {
        String text = error.getMessage();
        String code = error.code.equals(Words.BAD_ANSWER) && text.matches("(?s).*HTTP 5\\d\\d.*") ? Words.UNAVAILABLE : error.code;
        boolean says = text.contains("Fix:") || text.replace('\u00a0', ' ').contains("Solution :");
        String said = Client.forPeople("[" + code + "] " + text.trim());

        // An argument as Stata takes it: year=2024 and lang='fr' are year(2024) and lang(fr).
        said = said.replaceAll("(?<![\\w?&/.])(?!status=)([a-z]+(?:_[a-z]+)*)=(?:'([^']*)'|([\\w-]+))", "$1($2$3)");
        String hint = says || said.contains("maplestats find") ? "" : hint(code, tool, w);
        String vectors = Json.array(arguments.get("series_names")).stream().map(Json::text)
                .filter(name -> name.matches("[vV]?\\d+")).collect(Collectors.joining(" "));
        if (code.equals(Words.NOT_FOUND) && !vectors.isEmpty()) {
            hint = w.say("For a Statistics Canada vector, type maplestats vector " + vectors + ".",
                    "Pour un vecteur de Statistique Canada, tapez maplestats vector " + vectors + ".");
        }
        return Words.error(code, hint.isEmpty() ? said : said + "\n" + hint);
    }

    // Arguments ------------------------------------------------------------------------------

    /** Refuses an argument of the wrong type, as the server's own check of its tools does. */
    private void check(String tool, Map<String, Object> arguments, Words w) {
        Map<String, Object> schema = Json.object(listing(tool).get("inputSchema"));
        Map<String, Object> properties = Json.object(schema.get("properties"));
        Set<String> wrong = new LinkedHashSet<>();
        arguments.forEach((name, value) -> {
            List<String> tried = new ArrayList<>();
            for (Map<String, Object> form : Options.variants(properties.get(name), schema)) {
                String problem = problem(name, value, form, w);
                if (problem == null) {
                    return;
                }
                if (!"null".equals(form.get("type"))) {
                    tried.add(problem);
                }
            }
            wrong.addAll(tried);
        });
        if (!wrong.isEmpty()) {
            throw Words.error(Words.INVALID, w.say("Invalid input: " + tool + ": ", "Entrée invalide : " + tool + " : ")
                    + String.join("; ", wrong));
        }
    }

    private static String problem(String name, Object value, Map<String, Object> form, Words w) {
        String got = value instanceof String ? Words.quote((String) value)
                : value instanceof List ? Words.quote((List<?>) value) : value == null ? "None" : Json.write(value);
        got = got.length() <= 60 ? got : got.substring(0, 57) + "...";
        List<Object> choices = Json.array(form.get("enum"));
        if (!choices.isEmpty()) {
            List<String> quoted = choices.stream().map(choice -> Words.quote(Json.text(choice))).collect(Collectors.toList());
            String last = quoted.remove(quoted.size() - 1);
            String all = quoted.isEmpty() ? last : String.join(", ", quoted) + (w.french ? " ou " : " or ") + last;
            return choices.contains(value) ? null
                    : w.say(name + " must be one of " + all + " (got " + got + ")", name + " doit valoir " + all + " (reçu " + got + ")");
        }
        switch (Json.text(form.get("type"))) {
            case "integer":
                return value instanceof Long ? null : w.say(name + " must be a whole number (got " + got + ")",
                        name + " doit être un nombre entier (reçu " + got + ")");
            case "array":
                if (value instanceof List) {
                    List<Object> items = Json.array(value);
                    for (int i = 0; i < items.size(); i++) {
                        String problem = problem(name + "." + i, items.get(i), Json.object(form.get("items")), w);
                        if (problem != null) {
                            return problem;
                        }
                    }
                    return null;
                }
                return w.say(name + " must be a list (got " + got + ")", name + " doit être une liste (reçu " + got + ")");
            case "object":
                return value instanceof Map ? null : w.say(name + " must be an object (got " + got + ")",
                        name + " doit être un objet (reçu " + got + ")");
            case "boolean":
                return value instanceof Boolean ? null : w.say(name + " must be true or false (got " + got + ")",
                        name + " doit valoir true ou false (reçu " + got + ")");
            case "null":
                return value == null ? null : "";
            case "string":
                return value instanceof String ? null : w.say(name + " must be text (got " + got + ")",
                        name + " doit être du texte (reçu " + got + ")");
            default:
                return null;
        }
    }

    // What goes with a result ------------------------------------------------------------------

    /** Where a result comes from; `source` also names the licence in rules.json. */
    Map<String, Object> provenance(String source, String url, String schema, String freshness, String coverage,
            String limits, Words w) {
        String lang = w.french ? "fr" : "en";
        Map<String, Object> terms = Json.object(Json.object(RULES.get("sources")).get(source + " " + lang));
        return Client.map("source", source, "url", url, "queried_at", Instant.now().truncatedTo(ChronoUnit.MICROS).toString(),
                "as_of", null, "freshness", freshness, "coverage", coverage, "limits", limits, "cached", false, "lang", lang,
                "schema_name", schema, "licence", terms.get("licence"), "commercial_use", terms.get("commercial_use"),
                "caveats", new ArrayList<>(), "reproduce", terms.get("reproduce"));
    }

    private static boolean covers(Map<String, Object> rule, long table) {
        return Json.array(rule.get("tables")).contains(table);
    }

    /** The names of the fitness-for-use rules that a table has. */
    Set<String> ruleKeys(long table) {
        return SeriesNotes.objects(RULES.get("fitness")).stream().filter(rule -> covers(rule, table))
                .map(rule -> Json.text(rule.get("key"))).collect(Collectors.toSet());
    }

    /** Adds what to know before using the tables or the source of a result. */
    private static void addCaveats(String tool, Map<String, Object> result, Words w) {
        Set<Object> tables = new LinkedHashSet<>();
        tables.add(result.get("product_id"));
        if (result.get("series") instanceof List) {
            Json.array(result.get("series")).forEach(series -> tables.add(Json.object(series).get("product_id")));
        }
        Map<String, Object> provenance = Json.object(result.get("provenance"));
        Set<Object> notes = new LinkedHashSet<>(Json.array(provenance.get("caveats")));
        for (Map<String, Object> rule : SeriesNotes.objects(RULES.get("fitness"))) {
            if (Json.array(rule.get("tools")).contains(tool)
                    || tables.stream().anyMatch(table -> table instanceof Long && covers(rule, (Long) table))) {
                notes.add(rule.get(w.french ? "fr" : "en"));
            }
        }
        provenance.put("caveats", new ArrayList<>(notes));
    }

    /** Where Statistics Canada publishes the latest values that a series leaves out, or null. */
    String publishedElsewhere(long table, List<SeriesNotes.Member> members, Words w) {
        Map<String, Object> entry = Json.object(Json.object(RULES.get("elsewhere")).get("" + table));
        if (entry.isEmpty()) {
            return null;
        }
        boolean all = Json.object(entry.get("members")).entrySet().stream().allMatch(wanted -> members.stream()
                .anyMatch(own -> wanted.getKey().equals(own.dimension.get("dimensionNameEn"))
                        && wanted.getValue().equals(own.english())));
        return all ? Json.text(entry.get(w.french ? "fr" : "en")) : null;
    }

    /** One sentence when there are data after the end asked for, else null. */
    static String newerNote(LocalDate end, LocalDate latest, String arguments, String released, Words w) {
        if (latest == null || !latest.isAfter(end)) {
            return null;
        }
        LocalDate today = LocalDate.now(Wds.EASTERN);
        return w.pick(
                "Newer data exist: the series runs to " + latest + (released.isEmpty() ? "" : ", released " + released)
                        + ", after the end of the range asked for (" + end + "). Today is " + today + "; for the latest values"
                        + " pass " + arguments + " instead of a date range.",
                "Des données plus récentes existent : la série va jusqu'à " + latest
                        + (released.isEmpty() ? "" : ", publiée le " + released) + ", après la fin de la période demandée ("
                        + end + "). Nous sommes le " + today + " ; pour les valeurs les plus récentes, passez " + arguments
                        + " au lieu d'une plage de dates.");
    }
}
