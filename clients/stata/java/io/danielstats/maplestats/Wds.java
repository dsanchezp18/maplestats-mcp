package io.danielstats.maplestats;

import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.text.Normalizer;
import java.time.DateTimeException;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

/**
 * Statistics Canada's Web Data Service, read straight from Statistics Canada. Each method gives what
 * the MapleStats server's tool of the same use gives, by the rules of its modules/statcan/wds.
 */
final class Wds {
    private static final String BASE = "https://www150.statcan.gc.ca/t1/wds/rest/";
    private static final int DIMENSIONS = 10;
    private static final int MOST_MEMBERS = 2000;
    private static final int MOST_LISTED = 300;
    private static final int MOST_PERIODS = 3000;
    private static final int MOST_OBSERVATIONS = 60_000;
    private static final long LAST_VECTOR = 2_147_483_647L;
    private static final int SPACING_PERIODS = 5;

    static final ZoneId EASTERN = ZoneId.of("America/Toronto");

    // Statistics Canada's frequency codes as periods per year; those of occasional series do not say.
    private static final Map<Integer, Integer> PER_YEAR = Map.of(6, 12, 7, 6, 9, 4, 11, 2, 12, 1);
    private static final Set<Integer> OCCASIONAL = Set.of(18, 19, 20, 21);
    private static final Map<String, Integer> TITLE_PER_YEAR =
            Map.of("monthly", 12, "quarterly", 4, "semi-annual", 2, "annual", 1);
    private static final Pattern TITLE_FREQUENCY =
            Pattern.compile(", (monthly|quarterly|semi-annual|annual)$", Pattern.CASE_INSENSITIVE);

    // Units in percent, for when the list that names them cannot be read.
    private static final Set<String> RATE_CODES =
            Set.of("239", "242", "243", "244", "245", "246", "257", "358", "396", "431");

    // The columns that the server's SQL tools already use, which a dimension's name may not take.
    private static final List<String> TAKEN = List.of("vector_id", "product_id", "table_id", "coordinate", "ref_period",
            "value", "scale_multiplier", "decimals", "status", "symbol", "release_time", "series_title", "table_title", "unit",
            "scale", "frequency", "geography", "adjustment", "quality");

    private final Publisher publisher;
    private final Direct direct;
    private final Words w;

    Wds(Publisher publisher, Direct direct, Words w) {
        this.publisher = publisher;
        this.direct = direct;
        this.w = w;
    }

    // Requests ------------------------------------------------------------------------

    private static String reason(HttpResponse<byte[]> response) {
        try {
            return Json.text(Json.object(Json.parse(new String(response.body(), StandardCharsets.UTF_8))).get("message"));
        } catch (IllegalArgumentException error) {
            return "";
        }
    }

    private Object ask(String method, String query, Object body) {
        HttpResponse<byte[]> response = publisher.send(BASE + method + query, "application/json",
                body == null ? null : Json.write(body), w);
        int status = response.statusCode();
        if (status == 200) {
            return publisher.json(response, method, w);
        }
        String reason = reason(response);
        String said = reason.isEmpty() ? "" : " (" + reason + ")";
        if (status == 409) {
            throw w.fail(Words.LOCKED,
                    method + " answered HTTP 409" + said + ". StatCan locks its data during the 12am-8:30am ET update window and"
                            + " until a release is out. Retry after 8:30am ET on a release day.",
                    method + " a répondu HTTP 409" + said + ". Statistique Canada verrouille ses données pendant la mise à jour"
                            + " quotidienne (0 h - 8 h 30 HE) et tant qu'aucune diffusion n'est parue. Réessayez après"
                            + " 8 h 30 HE un jour de diffusion.");
        }
        if (status == 406) {
            throw w.fail(Words.INVALID,
                    method + " rejected the request (HTTP 406): " + (reason.isEmpty() ? "parameter not valid" : reason) + ".",
                    method + " a rejeté la requête (HTTP 406) : " + (reason.isEmpty() ? "paramètre non valide" : reason) + ".");
        }
        if (status == 404) {
            throw w.fail(Words.NOT_FOUND, method + ": nothing found" + said + ".", method + " : aucun résultat" + said + ".");
        }
        if (status == 429 || status >= 500) {
            throw w.fail(Words.UNAVAILABLE,
                    method + " failed with HTTP " + status + " after retries. Try again shortly.",
                    method + " a échoué (HTTP " + status + ") après plusieurs essais. Réessayez bientôt.");
        }
        throw w.fail(Words.BAD_ANSWER,
                method + " returned HTTP " + status + (reason.isEmpty() ? "" : ": " + reason) + ".",
                method + " a renvoyé HTTP " + status + (reason.isEmpty() ? "" : " : " + reason) + ".");
    }

    /** The object inside one {"status": "SUCCESS", "object": ...}. */
    private Map<String, Object> unwrap(Object answer, String method) {
        Map<String, Object> item = Json.object(answer);
        Object inside = item.get("object");
        if (!"SUCCESS".equals(item.get("status"))) {
            String text = inside instanceof String ? (String) inside : Json.write(inside);
            if (text.contains("does not exist") || text.contains("NOT_AVAILABLE")) {
                throw w.fail(Words.NOT_FOUND, method + ": " + text,
                        method + " : l'identifiant demandé n'existe pas ou n'est pas disponible dans le Service de données"
                                + " Web.");
            }
            throw w.fail(Words.BAD_ANSWER,
                    method + " returned status=" + Words.quote(Json.text(item.get("status"))) + ": " + text,
                    method + " a renvoyé le statut " + Words.quote(Json.text(item.get("status"))) + " : " + text);
        }
        Map<String, Object> object = Json.object(inside);
        Object code = object.get("responseStatusCode");
        if (code != null && !Long.valueOf(0).equals(code)) {
            throw w.fail(Words.NOT_FOUND,
                    method + ": no match for the requested identifier (responseStatusCode=" + code + ").",
                    method + " : aucune correspondance pour l'identifiant demandé (responseStatusCode=" + code + ").");
        }
        return object;
    }

    private Object first(String method, Object body) {
        List<Object> items = Json.array(ask(method, "", List.of(body)));
        return items.isEmpty() ? null : items.get(0);
    }

    /** Everything the service says of a table, every member of every dimension. */
    private Map<String, Object> cube(long table) {
        try {
            return publisher.kept("cube " + table,
                    () -> unwrap(first("getCubeMetadata", Client.map("productId", table)), "getCubeMetadata"));
        } catch (MapleStatsException error) {
            if (!error.code.equals(Words.NOT_FOUND)) {
                throw error;
            }
            throw w.fail(Words.NOT_FOUND, "Statistics Canada has no table " + table + ".",
                    "Statistique Canada n'a pas de tableau " + table + ".");
        }
    }

    /** What the codes of units, scales, frequencies, symbols and statuses mean. */
    private Map<String, Object> codes() {
        return publisher.kept("codes", () -> unwrap(ask("getCodeSets", "", null), "getCodeSets"));
    }

    /** What the service says of each vector: title, unit, scale and frequency. Unknown vectors are left out. */
    private Map<Long, Map<String, Object>> infos(Collection<Long> vectors) {
        List<Long> ids = new ArrayList<>(new TreeSet<>(vectors));
        return publisher.kept("info " + ids, () -> {
            List<Object> body = ids.stream().map(id -> Client.map("vectorId", id)).collect(Collectors.toList());
            Map<Long, Map<String, Object>> out = new HashMap<>();
            for (Object item : Json.array(ask("getSeriesInfoFromVector", "", body))) {
                Map<String, Object> info = Json.object(Json.object(item).get("object"));
                Object code = info.get("responseStatusCode");
                if ("SUCCESS".equals(Json.object(item).get("status")) && info.get("vectorId") instanceof Long
                        && (code == null || Long.valueOf(0).equals(code))) {
                    out.put((Long) info.get("vectorId"), info);
                }
            }
            return out;
        });
    }

    private Map<String, Object> info(long vector) {
        return unwrap(first("getSeriesInfoFromVector", Client.map("vectorId", vector)), "getSeriesInfoFromVector");
    }

    // Arguments -------------------------------------------------------------------------

    private static final Pattern DASHED = Pattern.compile("^\\d{2}-\\d{2}-\\d{4}(?:-\\d{2})?$");

    private long table(Object value) {
        String text = Json.text(value).trim();
        String digits = DASHED.matcher(text).matches() ? text.replace("-", "") : text;
        if (!digits.matches("[0-9]{8}|[0-9]{10}")) {
            String typed = value instanceof Number ? text : Words.quote(Json.text(value));
            throw w.fail(Words.INVALID,
                    typed + " is not a StatCan table number: use the 8-digit productId (18100004), or 18-10-0004 /"
                            + " 18-10-0004-01.",
                    typed + " n'est pas un numéro de tableau de Statistique Canada : utilisez l'identifiant à 8 chiffres"
                            + " (18100004), ou 18-10-0004 / 18-10-0004-01.");
        }
        return Long.parseLong(digits.substring(0, 8));
    }

    private static int number(Map<String, Object> arguments, String name, int otherwise) {
        return arguments.get(name) instanceof Number ? ((Number) arguments.get(name)).intValue() : otherwise;
    }

    private List<Long> vectors(Map<String, Object> arguments) {
        List<Long> asked = Json.array(arguments.get("vector_ids")).stream()
                .map(id -> id instanceof Number ? ((Number) id).longValue() : 0L).collect(Collectors.toList());
        if (asked.isEmpty()) {
            throw w.fail(Words.INVALID, "vector_ids must not be empty.", "vector_ids ne doit pas être vide.");
        }
        if (asked.size() > MOST_LISTED) {
            throw w.fail(Words.INVALID,
                    "WDS takes at most " + MOST_LISTED + " vectors per call, got " + asked.size() + "; split them into several"
                            + " calls, or use maplestats download for a whole table.",
                    "le WDS accepte au plus " + MOST_LISTED + " vecteurs par appel, reçu " + asked.size() + " ; répartissez-les"
                            + " sur plusieurs appels, ou utilisez maplestats download pour un tableau entier.");
        }
        List<Long> bad = asked.stream().filter(id -> id <= 0 || id > LAST_VECTOR).limit(5).collect(Collectors.toList());
        if (!bad.isEmpty()) {
            throw w.fail(Words.INVALID,
                    "Vector ids are positive numbers below " + w.count(LAST_VECTOR) + "; got " + bad + ". Write v41690973 as"
                            + " 41690973.",
                    "les identifiants de vecteur sont des nombres positifs inférieurs à " + w.count(LAST_VECTOR) + " ; reçu "
                            + bad + ". Écrivez v41690973 ainsi : 41690973.");
        }
        return new ArrayList<>(new LinkedHashSet<>(asked));
    }

    private void checkLatest(long latest) {
        if (latest < 1) {
            throw w.fail(Words.INVALID, "latest_n must be 1 or more.", "latest_n doit être 1 ou plus.");
        }
    }

    private void checkSize(long latest, int series, String en, String fr) {
        if (latest > MOST_PERIODS || series * latest > MOST_OBSERVATIONS) {
            throw w.fail(Words.INVALID,
                    "latest_n=" + latest + " for " + series + " " + en + " is too much to return inline (at most "
                            + MOST_PERIODS + " periods and " + w.count(MOST_OBSERVATIONS) + " observations per call); ask for"
                            + " fewer periods or " + en + ", or use maplestats download.",
                    "latest_n=" + latest + " pour " + series + " " + fr + " dépasse ce qui peut être renvoyé directement (au"
                            + " plus " + MOST_PERIODS + " périodes et " + w.count(MOST_OBSERVATIONS) + " observations par"
                            + " appel) ; demandez moins de périodes ou de " + fr + ", ou utilisez maplestats download.");
        }
    }

    private String padded(String typed) {
        String text = typed.trim();
        if (!text.contains(".")) {
            text = text.replace(",", ".").replace(" ", "");
        }
        List<String> parts = new ArrayList<>(Arrays.asList(text.split("\\.", -1)));
        if (parts.size() > DIMENSIONS) {
            throw w.fail(Words.INVALID,
                    "Coordinate " + Words.quote(text) + " has " + parts.size() + " dimensions; WDS coordinates have at most "
                            + DIMENSIONS + ".",
                    "La coordonnée " + Words.quote(text) + " compte " + parts.size() + " dimensions; les coordonnées du SDW en"
                            + " comptent au plus " + DIMENSIONS + ".");
        }
        for (String part : parts) {
            if (!part.matches("[0-9]+")) {
                throw w.fail(Words.INVALID,
                        "Coordinate part " + Words.quote(part) + " is not numeric in " + Words.quote(text),
                        "La partie " + Words.quote(part) + " de la coordonnée " + Words.quote(text) + " n'est pas numérique.");
            }
        }
        while (parts.size() < DIMENSIONS) {
            parts.add("0");
        }
        return String.join(".", parts);
    }

    private List<String> coordinates(Map<String, Object> arguments, long latest) {
        List<Object> asked = new ArrayList<>();
        if (!Json.text(arguments.get("coordinate")).isEmpty()) {
            asked.add(arguments.get("coordinate"));
        }
        asked.addAll(Json.array(arguments.get("coordinates")));
        if (asked.isEmpty()) {
            throw w.fail(Words.INVALID, "Pass at least one coordinate.", "Indiquez au moins une coordonnée.");
        }
        checkLatest(latest);
        List<String> out = new ArrayList<>(asked.stream().map(item -> padded(Json.text(item)))
                .collect(Collectors.toCollection(LinkedHashSet::new)));
        if (out.size() > MOST_LISTED) {
            throw w.fail(Words.INVALID,
                    "WDS takes at most " + MOST_LISTED + " coordinates per call, got " + out.size() + "; split them into several"
                            + " calls, or use maplestats download for a whole table.",
                    "le WDS accepte au plus " + MOST_LISTED + " coordonnées par appel, reçu " + out.size()
                            + " ; répartissez-les sur plusieurs appels, ou utilisez maplestats download pour un"
                            + " tableau entier.");
        }
        checkCoordinates(latest, out);
        return out;
    }

    private void checkCoordinates(long latest, List<String> coordinates) {
        if (coordinates.size() > 1) {
            checkSize(latest, coordinates.size(), "coordinates", "coordonnées");
        }
    }

    /** A day, from YYYY-MM-DD or from a month, widened to its first or last day. */
    private LocalDate day(Map<String, Object> arguments, String name, boolean end) {
        String typed = Json.text(arguments.get(name));
        String text = typed.trim();
        String shown = Words.quote(typed);
        try {
            if (text.matches("\\d{4}-\\d{2}")) {
                int month = Integer.parseInt(text.substring(5));
                if (month < 1 || month > 12) {
                    throw w.fail(Words.INVALID, name + " has no month " + month + ": " + shown + ".",
                            name + " : mois invalide " + shown + ".");
                }
                LocalDate first = LocalDate.parse(text + "-01");
                return end ? first.withDayOfMonth(first.lengthOfMonth()) : first;
            }
            if (text.matches("\\d{4}-\\d{2}-\\d{2}")) {
                return LocalDate.parse(text);
            }
        } catch (DateTimeException error) {
            throw w.fail(Words.INVALID, name + " is not a real date: " + shown + ".", name + " n'est pas valide : " + shown + ".");
        }
        throw w.fail(Words.INVALID, name + " must be YYYY-MM-DD (or YYYY-MM), got " + shown + ".",
                name + " doit être AAAA-MM-JJ (ou AAAA-MM), reçu " + shown + ".");
    }

    // Observations ------------------------------------------------------------------------

    private static LocalDate date(Map<String, Object> row) {
        return LocalDate.parse(Json.text(row.get("ref_period")));
    }

    private static List<Map<String, Object>> rows(Map<String, Object> series) {
        return SeriesNotes.objects(series.get("observations"));
    }

    private static long id(Map<String, Object> series) {
        return ((Number) series.get("vector_id")).longValue();
    }

    /** Code to description, for the codes that come with each observation; null when they cannot be read. */
    private Map<String, String> legend() {
        Map<String, Object> codes;
        try {
            codes = codes();
        } catch (MapleStatsException error) {
            if (!Words.soft(error)) {
                throw error;
            }
            return null;
        }
        Map<String, String> out = new HashMap<>();
        for (String family : List.of("symbol", "status", "securityLevel")) {
            for (Map<String, Object> entry : SeriesNotes.objects(codes.get(family))) {
                out.put(family + " " + Json.text(entry.get(family + "Code")).trim(),
                        w.own(entry.get(family + "DescEn"), entry.get(family + "DescFr")));
            }
        }
        return out;
    }

    private String legendNote(Map<String, String> legend) {
        return legend != null ? null : w.say(
                "symbol, status and security-level codes are not decoded: getCodeSets did not answer",
                "les codes de symbole, de statut et de niveau de sécurité ne sont pas décodés : getCodeSets n'a pas répondu");
    }

    private static String described(Map<String, String> legend, String family, int code) {
        String text = legend == null ? null : legend.get(family + " " + code);
        return text == null || text.isEmpty() ? null : text;
    }

    /** A release time in UTC: the service writes Ottawa's time, without saying so. */
    private static String released(String raw) {
        if (raw.isEmpty()) {
            return null;
        }
        OffsetDateTime time;
        try {
            time = OffsetDateTime.parse(raw);
        } catch (DateTimeException local) {
            time = LocalDateTime.parse(raw.replace(' ', 'T')).atZone(EASTERN).toOffsetDateTime();
        }
        return time.withOffsetSameInstant(ZoneOffset.UTC).format(DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss'Z'"));
    }

    private Map<String, Object> observation(Map<String, Object> point, Map<String, String> legend) {
        String period = Json.text(point.get("refPer") != null ? point.get("refPer") : point.get("refPerRaw"));
        if (period.isEmpty()) {
            throw w.fail(Words.BAD_ANSWER, "Observation is missing refPer/refPerRaw: " + Json.write(point),
                    "Il manque refPer/refPerRaw dans l'observation : " + Json.write(point));
        }
        int scalar = SeriesNotes.whole(point.get("scalarFactorCode"));
        int symbol = SeriesNotes.whole(point.get("symbolCode"));
        int status = SeriesNotes.whole(point.get("statusCode"));
        int security = SeriesNotes.whole(point.get("securityLevelCode"));
        Map<String, Object> row = Client.map("ref_period", period);
        if (!Json.text(point.get("refPer2")).isEmpty()) {
            String start = Json.text(point.get("refPerRaw") != null ? point.get("refPerRaw") : point.get("refPer"));
            String end = Json.text(point.get("refPerRaw2") != null ? point.get("refPerRaw2") : point.get("refPer2"));
            row.put("ref_period_span", start.substring(0, Math.min(10, start.length())) + "/"
                    + end.substring(0, Math.min(10, end.length())));
        }
        Object value = point.get("value");
        row.put("value", value instanceof Number ? Double.valueOf(((Number) value).doubleValue()) : null);
        row.put("decimals", (long) SeriesNotes.whole(point.get("decimals")));
        row.put("scalar_factor_code", (long) scalar);
        row.put("scale_multiplier", Math.round(Math.pow(10, scalar)));
        row.put("symbol_code", (long) symbol);
        row.put("status_code", (long) status);
        row.put("security_level_code", (long) security);
        row.put("release_time", released(Json.text(point.get("releaseTime"))));
        row.put("symbol", described(legend, "symbol", symbol));
        row.put("status", described(legend, "status", status));
        row.put("security_level", described(legend, "securityLevel", security));
        return row;
    }

    private Map<String, Object> series(Map<String, Object> object, Map<String, String> legend) {
        List<Object> observations = new ArrayList<>();
        Json.array(object.get("vectorDataPoint")).forEach(point -> observations.add(observation(Json.object(point), legend)));
        return Client.map("product_id", object.get("productId"), "coordinate", object.get("coordinate"),
                "vector_id", object.get("vectorId"), "context", null, "observations", observations, "transformed", null);
    }

    private Map<String, Object> provenance(String method, String schema, List<String> limits) {
        String joined = limits.stream().filter(note -> note != null).collect(Collectors.joining("; "));
        return direct.provenance("statcan-wds", BASE + method, "statcan.wds." + schema, null, null,
                joined.isEmpty() ? null : joined, w);
    }

    private String failedNote(int failed, String en, String fr) {
        return failed == 0 ? null : w.say(failed + " " + en + "(s) returned no data, see `failed`",
                failed + " " + fr + "(s) sans données, voir `failed`");
    }

    /** The vectors served, in the order asked, and the ones that are not. */
    private Map<String, Object> vectorSet(List<Object> items, List<Long> vectors, String method) {
        Map<String, String> legend = legend();
        List<Object> served = new ArrayList<>();
        List<Object> failed = new ArrayList<>();
        List<String> unnamed = new ArrayList<>();
        for (int i = 0; i < items.size(); i++) {
            try {
                served.add(series(unwrap(items.get(i), method), legend));
            } catch (MapleStatsException error) {
                if (!Words.soft(error)) {
                    throw error;
                }
                Map<String, Object> detail = Json.object(Json.object(items.get(i)).get("object"));
                Object echoed = detail.get("vectorId");
                Object code = detail.get("responseStatusCode");
                String reason = code == null ? error.getMessage()
                        : w.say("no data for this vector (code " + code + ")", "aucune donnée pour ce vecteur (code " + code + ")");
                if (echoed instanceof Long && (long) echoed > 0) {
                    failed.add(Client.map("vector_id", echoed, "reason", reason));
                } else {
                    unnamed.add(reason);
                }
            }
        }

        // Every vector asked for is served or listed, also one that the answer does not mention.
        Set<Object> answered = new HashSet<>();
        served.forEach(series -> answered.add(id(Json.object(series))));
        failed.forEach(item -> answered.add(Json.object(item).get("vector_id")));
        for (Long vector : vectors) {
            if (answered.add(vector)) {
                failed.add(Client.map("vector_id", vector, "reason", !unnamed.isEmpty() ? unnamed.remove(0)
                        : w.say("Statistics Canada's answer left this vector out", "la réponse de Statistique Canada omet ce vecteur")));
            }
        }
        served.sort((a, b) -> Integer.compare(place(vectors, a), place(vectors, b)));
        if (served.isEmpty() && !failed.isEmpty()) {
            String ids = failed.stream().map(item -> Json.text(Json.object(item).get("vector_id")))
                    .collect(Collectors.joining(", ", "[", "]"));
            String reason = Json.text(Json.object(failed.get(0)).get("reason"));
            throw w.fail(Words.NOT_FOUND,
                    method + ": none of the vectors " + ids + " returned data (" + reason + ").",
                    method + " : aucun des vecteurs " + ids + " n'a de données (" + reason + ").");
        }
        return Client.map("series", served, "failed", failed, "provenance", provenance(method, "VectorDataSet",
                Arrays.asList(failedNote(failed.size(), "vector", "vecteur"), legendNote(legend))));
    }

    private static int place(List<Long> vectors, Object series) {
        int at = vectors.indexOf(id(Json.object(series)));
        return at < 0 ? vectors.size() : at;
    }

    private Map<String, Object> latest(List<Long> vectors, long latest) {
        checkLatest(latest);
        checkSize(latest, vectors.size(), "vectors", "vecteurs");
        String method = "getDataFromVectorsAndLatestNPeriods";
        List<Object> body = vectors.stream().map(id -> Client.map("vectorId", id, "latestN", latest))
                .collect(Collectors.toList());
        return vectorSet(Json.array(ask(method, "", body)), vectors, method);
    }

    private Map<String, Object> range(List<Long> vectors, LocalDate start, LocalDate end) {
        String method = "getDataFromVectorByReferencePeriodRange";
        String query = Publisher.query(Client.map(
                "vectorIds", vectors.stream().map(String::valueOf).collect(Collectors.joining(",")),
                "startRefPeriod", start.toString(), "endReferencePeriod", end.toString()));
        return vectorSet(Json.array(ask(method, query, null)), vectors, method);
    }

    private Map<String, Object> latest(long table, List<String> asked, long latest) {
        checkCoordinates(latest, asked);
        String method = "getDataFromCubePidCoordAndLatestNPeriods";
        List<String> ordered = new ArrayList<>(new TreeSet<>(asked));
        List<Object> body = ordered.stream()
                .map(coordinate -> Client.map("productId", table, "coordinate", coordinate, "latestN", latest))
                .collect(Collectors.toList());
        List<Object> items = Json.array(ask(method, "", body));
        Map<String, String> legend = legend();
        Map<String, Map<String, Object>> served = new HashMap<>();
        for (int i = 0; i < items.size(); i++) {
            Map<String, Object> object;
            try {
                object = unwrap(items.get(i), method);
            } catch (MapleStatsException error) {
                if (!Words.soft(error)) {
                    throw error;
                }
                continue;
            }
            String echoed = Json.text(object.get("coordinate"));
            String key = echoed.isEmpty() ? "" : padded(echoed);
            served.put(!asked.contains(key) && i < ordered.size() ? ordered.get(i) : key, object);
        }
        List<Object> failed = new ArrayList<>();
        for (String coordinate : asked) {
            if (served.containsKey(coordinate)) {
                continue;
            }
            MapleStatsException why = missing(table, coordinate, method);
            if (asked.size() == 1) {
                throw why;
            }
            failed.add(Client.map("product_id", table, "coordinate", coordinate, "reason", why.getMessage()));
        }
        if (served.isEmpty()) {
            List<String> reasons = failed.stream().limit(3).map(item -> Json.text(Json.object(item).get("reason")))
                    .collect(Collectors.toList());
            throw w.fail(Words.NOT_FOUND,
                    method + ": none of the coordinates of table " + table + " returned data. " + String.join("; ", reasons),
                    method + " : aucune coordonnée du tableau " + table + " n'a de données. " + String.join(" ; ", reasons));
        }
        List<Object> series = new ArrayList<>();
        asked.stream().filter(served::containsKey).forEach(coordinate -> series.add(series(served.get(coordinate), legend)));
        Map<String, Object> out = new LinkedHashMap<>(Json.object(series.get(0)));
        if (asked.size() > 1) {
            out.put("observations", new ArrayList<>());
        }
        out.put("series", asked.size() > 1 ? series : null);
        out.put("failed", failed);
        out.put("filled_dimensions", new ArrayList<>());
        out.put("provenance", provenance(method, "VectorData",
                Arrays.asList(failedNote(failed.size(), "coordinate", "coordonnée"), legendNote(legend))));
        return out;
    }

    private String someMembers(Map<String, Object> dimension) {
        List<Object> members = Json.array(dimension.get("member"));
        String listed = members.stream().limit(8).map(Json::object)
                .map(m -> Json.text(m.get("memberId")) + "=" + Json.text(m.get(w.french ? "memberNameFr" : "memberNameEn")))
                .collect(Collectors.joining(", "));
        return members.size() > 8 ? listed + ", ..." : listed;
    }

    /** Why a table has no series at a coordinate. */
    private MapleStatsException missing(long table, String coordinate, String method) {
        Map<String, Object> cube;
        try {
            cube = cube(table);
        } catch (MapleStatsException error) {
            if (error.code.equals(Words.NOT_FOUND)) {
                return w.fail(Words.NOT_FOUND,
                        method + ": table " + table + " does not exist in WDS. Fix: find the table with"
                                + " maplestats find and words of its subject.",
                        method + " : le tableau " + table + " n'existe pas dans le SDW. Solution : trouvez le tableau avec"
                                + " maplestats find et des mots de son sujet.");
            }
            if (!Words.soft(error)) {
                throw error;
            }
            return w.fail(Words.NOT_FOUND,
                    method + ": table " + table + " has no series at coordinate " + coordinate + ". Fix: list the members with"
                            + " maplestats table " + table + " and build the coordinate from their member"
                            + " ids, one per dimension in order.",
                    method + " : le tableau " + table + " n'a pas de série à la coordonnée " + coordinate + ". Solution :"
                            + " listez les membres avec maplestats table " + table + " et formez la"
                            + " coordonnée avec leurs identifiants, une dimension à la fois.");
        }
        String key = w.french ? "dimensionNameFr" : "dimensionNameEn";
        List<String> ids = Arrays.asList(coordinate.split("\\."));
        List<Map<String, Object>> dimensions = SeriesNotes.objects(cube.get("dimension"));
        int count = dimensions.size();
        if (ids.subList(count, ids.size()).stream().anyMatch(part -> !part.equals("0"))) {
            String shorter = String.join(".", ids.subList(0, count));
            return w.fail(Words.INVALID,
                    method + ": table " + table + " has " + count + " dimensions, and the coordinate names more. Fix: use "
                            + shorter + ", one member id per dimension in order.",
                    method + " : le tableau " + table + " a " + count + " dimensions, et la coordonnée en nomme davantage."
                            + " Solution : utilisez " + shorter + ", un identifiant de membre par dimension, dans l'ordre.");
        }
        List<String> labels = new ArrayList<>();
        for (Map<String, Object> dimension : dimensions) {
            int position = SeriesNotes.whole(dimension.get("dimensionPositionId"));
            String name = Json.text(dimension.get(key));
            String raw = ids.get(position - 1);
            List<Map<String, Object>> members = SeriesNotes.objects(dimension.get("member"));
            Map<String, Object> member = members.stream()
                    .filter(m -> Json.text(m.get("memberId")).equals(raw.replaceFirst("^0+(?=.)", ""))).findFirst().orElse(null);
            if (member != null) {
                String text = Json.text(member.get(w.french ? "memberNameFr" : "memberNameEn"));
                labels.add(name + " = " + (text.isEmpty() ? raw : text));
                continue;
            }
            if (ids.subList(position - 1, ids.size()).stream().allMatch("0"::equals)) {
                String order = dimensions.stream().map(d -> Json.text(d.get(key))).collect(Collectors.joining(", "));
                return w.fail(Words.INVALID,
                        method + ": table " + table + " has " + count + " dimensions (" + order + ") and the coordinate gives"
                                + " only " + (position - 1) + ". Fix: give one member id for each, in that order; dimension "
                                + position + ": " + someMembers(dimension) + ".",
                        method + " : le tableau " + table + " a " + count + " dimensions (" + order + ") et la coordonnée n'en"
                                + " donne que " + (position - 1) + ". Solution : donnez un identifiant de membre pour chacune,"
                                + " dans cet ordre ; dimension " + position + " : " + someMembers(dimension) + ".");
            }
            return w.fail(Words.INVALID,
                    method + ": dimension " + position + " (" + name + ") of table " + table + " has no member " + raw
                            + "; it has " + members.size() + " members: " + someMembers(dimension) + ". Fix: maplestats"
                            + " table " + table + " lists them.",
                    method + " : la dimension " + position + " (" + name + ") du tableau " + table + " n'a pas de membre " + raw
                            + " ; elle en compte " + members.size() + " : " + someMembers(dimension) + ". Solution : maplestats"
                            + " table " + table + " les énumère.");
        }
        return w.fail(Words.NOT_FOUND,
                method + ": Statistics Canada does not publish a series for this combination in table " + table + ": "
                        + String.join("; ", labels) + ". Every member exists, but not every combination of members is published"
                        + " (city CPI, for one, has only a few components). Fix: try the"
                        + " nearest published one, such as a broader geography (the province or Canada) or a parent member;"
                        + " maplestats table " + table + " lists them.",
                method + " : Statistique Canada ne publie pas de série pour cette combinaison dans le tableau " + table + " : "
                        + String.join(" ; ", labels) + ". Chaque membre existe, mais toutes les combinaisons ne sont pas"
                        + " publiées (l'IPC des villes, par exemple, n'a que quelques composantes). Solution : essayez"
                        + " la plus proche qui l'est, par exemple une géographie plus large (la province ou le Canada) ou un"
                        + " membre parent ; maplestats table " + table + " les énumère.");
    }

    // What each series measures --------------------------------------------------------------

    static String tableNumber(long table) {
        String digits = String.format(Locale.ROOT, "%08d", table);
        return digits.substring(0, 2) + "-" + digits.substring(2, 4) + "-" + digits.substring(4, 8) + "-01";
    }

    /** The description of a code in the lists of codes(), or null. */
    private String code(Map<String, Object> codes, String list, String field, String text, Object code) {
        if (code == null) {
            return null;
        }
        for (Map<String, Object> entry : SeriesNotes.objects(codes.get(list))) {
            if (Json.text(entry.get(field)).equals(Json.text(code))) {
                String found = w.own(entry.get(text + "En"), entry.get(text + "Fr"));
                return found.isEmpty() ? null : found;
            }
        }
        return null;
    }

    private String frequency(Map<String, Object> codes, Object code) {
        return code(codes, "frequency", "frequencyCode", "frequencyDesc", code);
    }

    private static Integer titlePerYear(Object title) {
        Matcher found = TITLE_FREQUENCY.matcher(Json.text(title).trim());
        return found.find() ? TITLE_PER_YEAR.get(found.group(1).toLowerCase(Locale.ROOT)) : null;
    }

    private static List<LocalDate> dates(List<Map<String, Object>> rows) {
        return rows.stream().map(Wds::date).collect(Collectors.toList());
    }

    private List<String> unitNotes(String unit) {
        String low = unit.toLowerCase(Locale.ROOT);
        if (low.contains("constant") && low.contains("dollar")) {
            return List.of(w.say(
                    "Unit is " + unit + ": inflation-adjusted (real) dollars. Growth computed from it is real growth. Do not set"
                            + " it beside growth in a current-dollar (nominal) series, such as rents, without converting one"
                            + " of them or saying they differ.",
                    "Unité : " + unit + ", soit des dollars corrigés de l'inflation (réels). La croissance calculée est réelle ;"
                            + " ne la comparez pas à celle d'une série en dollars courants (nominaux), comme les loyers, sans"
                            + " convertir l'une des deux ou le signaler."));
        }
        if (Set.of("dollars", "current dollars", "dollars courants").contains(low)) {
            return List.of(w.say("Unit is current (nominal) dollars, not adjusted for inflation.",
                    "Unité : dollars courants (nominaux), non corrigés de l'inflation."));
        }
        if (low.replace(" ", "").contains("=100")) {
            return List.of(w.say(
                    "Unit is an index (" + unit + "), not a price or dollar level: quote changes as percentages of the index.",
                    "Unité : un indice (" + unit + "), pas un prix ni un montant ; exprimez les variations en pourcentage de"
                            + " l'indice."));
        }
        return List.of();
    }

    /** When a series has values, asked only for one with none in the window. */
    private String emptyNote(long vector) {
        List<String> days = new ArrayList<>();
        String method = "getDataFromVectorsAndLatestNPeriods";
        try {
            Object answer = first(method, Client.map("vectorId", vector, "latestN", MOST_PERIODS));
            for (Map<String, Object> point : SeriesNotes.objects(unwrap(answer, method).get("vectorDataPoint"))) {
                if (point.get("value") != null && point.get("refPer") != null) {
                    days.add(Json.text(point.get("refPer")));
                }
            }
        } catch (MapleStatsException error) {
            if (!Words.soft(error)) {
                throw error;
            }
        }
        if (days.isEmpty()) {
            return w.say(
                    "No observations in the requested window. To see the periods this series covers, type maplestats vector v"
                            + vector + ", from(.)",
                    "Aucune observation dans la période demandée. Pour voir les périodes que couvre cette série, tapez"
                            + " maplestats vector v" + vector + ", from(.)");
        }
        days.sort(null);
        String first = days.get(0);
        String last = days.get(days.size() - 1);
        return w.say(
                "No observations in the requested window. This series has values from " + first + " to " + last
                        + " only. Do not estimate a value for a period it does not cover.",
                "Aucune observation dans la période demandée. Cette série a des valeurs du " + first + " au " + last
                        + " seulement. N'estimez pas de valeur hors de cette période.");
    }

    private static String nullable(String text) {
        return text.isEmpty() ? null : text;
    }

    private Map<String, Object> context(Map<String, Object> series, Map<String, Object> info, Map<String, Object> cube,
            Map<String, Object> codes) {
        long table = ((Number) series.get("product_id")).longValue();
        String coordinate = Json.text(series.get("coordinate"));
        List<Map<String, Object>> rows = rows(series);
        List<SeriesNotes.Member> own = cube == null ? List.of() : SeriesNotes.members(cube, coordinate);
        List<Object> members = new ArrayList<>();
        String geography = null;
        Object unitCode = info.get("memberUomCode");
        for (SeriesNotes.Member one : own) {
            String dimension = w.own(one.dimension.get("dimensionNameEn"), one.dimension.get("dimensionNameFr"));
            String member = w.own(one.member.get("memberNameEn"), one.member.get("memberNameFr"));
            members.add(Client.map("dimension", dimension, "member", member, "member_id", one.member.get("memberId")));
            boolean place = Json.text(one.dimension.get("dimensionNameEn")).startsWith("Geograph")
                    || SeriesNotes.whole(one.dimension.get("dimensionPositionId")) == 1 && one.member.get("geoLevel") != null;
            if (geography == null && place) {
                geography = member;
            }
            if (unitCode == null) {
                unitCode = one.member.get("memberUomCode");
            }
        }
        Object scalar = info.get("scalarFactorCode");
        if (scalar == null && !rows.isEmpty()) {
            scalar = rows.get(0).get("scalar_factor_code");
        }
        Object frequencyCode = info.get("frequencyCode");
        if (frequencyCode == null && cube != null) {
            frequencyCode = cube.get("frequencyCode");
        }
        String unit = null;
        String scale = null;
        String frequency = null;
        String frequencyNote = null;
        if (codes != null) {
            unit = code(codes, "uom", "memberUomCode", "memberUom", unitCode);
            scale = code(codes, "scalar", "scalarFactorCode", "scalarFactorDesc", scalar);
            frequency = frequency(codes, frequencyCode);

            // Code 21 says how often a release may come, not how far apart the periods are.
            if (frequency != null && Long.valueOf(21).equals(frequencyCode)) {
                Integer perYear = titlePerYear(cube == null ? null : cube.get("cubeTitleEn"));
                Integer spacing = perYear == null ? Transform.spacing(dates(rows)) : perYear;
                Integer regular = PER_YEAR.entrySet().stream().filter(entry -> entry.getValue().equals(spacing))
                        .map(Map.Entry::getKey).findFirst().orElse(null);
                String words = frequency(codes, regular);
                String label = frequency;
                if (words == null) {
                    frequencyNote = w.say(
                            "The frequency " + Words.quote(label) + " is StatCan's release code (21), not the spacing of the"
                                    + " periods: read that from the dates.",
                            "La fréquence « " + label + " » est le code de diffusion de StatCan (21), pas l'espacement des"
                                    + " périodes : lisez-le dans les dates.");
                } else {
                    frequency = words;
                    frequencyNote = w.say(
                            "StatCan's own frequency label for this table is " + Words.quote(label) + " (code 21); its periods"
                                    + " are " + words.toLowerCase(Locale.ROOT) + ".",
                            "StatCan donne à ce tableau la fréquence « " + label + " » (code 21) ; ses périodes ont une"
                                    + " fréquence " + words.toLowerCase(Locale.ROOT) + ".");
                }
            }
        }

        // A member in chained or constant dollars says more than a unit of "Dollars".
        SeriesNotes reader = new SeriesNotes(w);
        int code = SeriesNotes.whole(frequencyCode);
        List<Object> notes = new ArrayList<>();
        if (unit != null && SeriesNotes.priceBasis(own) == null) {
            notes.addAll(unitNotes(unit));
        }
        if (cube != null) {
            notes.addAll(reader.metadata(cube, info, own, direct.ruleKeys(table)));
        }
        notes.add(frequencyNote);
        notes.add(reader.span(rows));
        notes.addAll(reader.flags(rows, code));
        if (cube != null && !SeriesNotes.trailing(rows).isEmpty()) {
            notes.add(reader.otherAggregate(cube, coordinate));
            notes.add(direct.publishedElsewhere(table, own, w));
        }
        if (scale != null && SeriesNotes.whole(scalar) != 0) {
            notes.add(w.say("Values are in " + scale + ": multiply value by scale_multiplier for the full figure.",
                    "Valeurs en " + scale + " : multipliez value par scale_multiplier pour le chiffre entier."));
        }
        if (rows.isEmpty()) {
            notes.add(emptyNote(id(series)));
        }
        notes.removeIf(note -> note == null);

        String title = cube == null ? null : nullable(w.own(cube.get("cubeTitleEn"), cube.get("cubeTitleFr")));
        String tableRelease = cube == null ? null : nullable(Json.text(cube.get("releaseTime")));
        return Client.map(
                "citation", citation(table, id(series), title, rows, tableRelease),
                "table_id", tableNumber(table),
                "table_title", title,
                "table_url", "https://www150.statcan.gc.ca/t1/tbl1/" + (w.french ? "fr" : "en") + "/tv.action?pid="
                        + String.format(Locale.ROOT, "%08d", table) + "01",
                "series_title", nullable(w.own(info.get("SeriesTitleEn"), info.get("SeriesTitleFr"))),
                "unit", unit,
                "scale", scale,
                "frequency", frequency,
                "geography", geography,
                "members", members,
                "table_release_time", tableRelease,
                "first_period", cube == null ? null : day(cube.get("cubeStartDate")),
                "last_period", cube == null ? null : day(cube.get("cubeEndDate")),
                "notes", notes);
    }

    private static String day(Object value) {
        String text = Json.text(value);
        return text.matches("\\d{4}-\\d{2}-\\d{2}.*") ? text.substring(0, 10) : null;
    }

    private String citation(long table, long vector, String title, List<Map<String, Object>> rows, String tableRelease) {
        String released = rows.stream().map(row -> Json.text(row.get("release_time"))).max(String::compareTo).orElse("");
        released = released.isEmpty() ? Json.text(tableRelease) : released;
        released = released.substring(0, Math.min(10, released.length()));
        String text = w.french ? "Statistique Canada. Tableau " : "Statistics Canada. Table ";
        text += tableNumber(table) + (title == null ? "" : ", " + title);
        text += vector > 0 ? (w.french ? ". Vecteur v" : ". Vector v") + vector + "." : ".";
        return released.isEmpty() ? text : text + (w.french ? " Diffusé le " : " Released ") + released + ".";
    }

    /** The series of a result with what each one measures; what could not be read is said in its limits. */
    private Map<String, Object> described(Map<String, Object> result) {
        List<Map<String, Object>> all = result.get("series") == null ? List.of(result)
                : SeriesNotes.objects(result.get("series"));
        if (all.isEmpty()) {
            return result;
        }
        List<String> missing = new ArrayList<>();
        Map<Long, Map<String, Object>> infos = soft("getSeriesInfoFromVector", missing,
                () -> infos(all.stream().map(Wds::id).collect(Collectors.toList())));
        Map<Long, Map<String, Object>> cubes = new HashMap<>();
        for (Map<String, Object> series : all) {
            long table = ((Number) series.get("product_id")).longValue();
            if (!cubes.containsKey(table)) {
                cubes.put(table, soft("getCubeMetadata " + table, missing, () -> cube(table)));
            }
        }
        Map<String, Object> codes = soft("getCodeSets", missing, this::codes);
        for (Map<String, Object> series : all) {
            Map<String, Object> info = infos == null ? null : infos.get(id(series));
            series.put("context", context(series, info == null ? Map.of() : info, cubes.get(series.get("product_id")), codes));
        }
        if (!missing.isEmpty()) {
            Map<String, Object> provenance = Json.object(result.get("provenance"));
            String list = String.join(", ", missing);
            provenance.put("limits", Words.join(Json.text(provenance.get("limits")), w.say(
                    "series context is incomplete: " + list + " did not answer",
                    "le contexte des séries est incomplet : " + list + " n'a pas répondu")));
        }
        return result;
    }

    private static <T> T soft(String what, List<String> missing, java.util.function.Supplier<T> read) {
        try {
            return read.get();
        } catch (MapleStatsException error) {
            if (!Words.soft(error)) {
                throw error;
            }
            missing.add(what);
            return null;
        }
    }

    // Computed values -------------------------------------------------------------------------

    /** The series with its computed values, and only the published ones of the same periods. */
    private void compute(Map<String, Object> series, Map<String, Object> known, Transform request, Integer latest,
            LocalDate from, LocalDate to) {
        Map<String, Object> info = known == null ? info(id(series)) : known;
        List<Map<String, Object>> rows = rows(series);
        Integer coded = PER_YEAR.get(SeriesNotes.whole(info.get("frequencyCode")));
        Integer source = coded == null ? Transform.spacing(dates(rows)) : coded;
        Map<String, Object> codes = soft("", new ArrayList<>(), this::codes);
        Object unitCode = info.get("memberUomCode");
        String unit = codes == null ? null : code(codes, "uom", "memberUomCode", "memberUom", unitCode);
        int scalar = SeriesNotes.whole(info.get("scalarFactorCode"));
        String scale = codes == null ? null
                : code(codes, "scalar", "scalarFactorCode", "scalarFactorDesc", info.get("scalarFactorCode"));
        String units = unit == null ? "" : scalar != 0 && scale != null
                ? w.say(unit + ", in " + scale, unit + ", en " + scale) : unit;
        String title = Json.text(info.get("SeriesTitleEn"));
        String named = unit != null ? unit : !RATE_CODES.contains(Json.text(unitCode)) ? ""
                : Json.text(unitCode).equals("257") ? "Rate" : "Percent";
        List<Transform.Point> points = rows.stream().map(row -> new Transform.Point(date(row), (Double) row.get("value")))
                .collect(Collectors.toList());
        Map<String, Object> computed = request.compute(points, source, Transform.rateUnit(named, title), units, title,
                from, to, latest, w);
        List<Object> notes = Json.array(computed.get("notes"));
        String applied = Json.text(computed.get("transform"));
        String unread = unread(computed, applied, request, points);
        if (unread != null) {
            notes.add(unread);
        }
        if ((applied.equals("diff") || applied.equals("yoy_diff")) && scalar != 0 && scale != null) {
            String factor = String.format(Locale.ROOT, "%,d", Math.round(Math.pow(10, scalar)));
            notes.add(w.say(
                    "Differences are in the published units (" + scale + "): multiply by " + factor + " for units, as for the"
                            + " published values. Percent changes do not depend on the scale.",
                    "Les différences sont dans les unités publiées (" + scale + ") : multipliez par " + factor.replace(',', ' ')
                            + " pour les unités, comme pour les valeurs publiées. Les variations en pourcentage ne dépendent"
                            + " pas de l'échelle."));
        }
        series.put("transformed", computed);

        List<Map<String, Object>> dated = SeriesNotes.objects(computed.get("points"));
        Integer out = request.outPerYear(source);
        if (!dated.isEmpty()) {
            LocalDate first = LocalDate.parse(Json.text(dated.get(0).get("ref_date")));
            LocalDate last = Transform.shift(LocalDate.parse(Json.text(dated.get(dated.size() - 1).get("ref_date"))),
                    12 / (out == null ? 12 : out));
            rows.removeIf(row -> date(row).isBefore(first) || !date(row).isBefore(last));
        } else if (!request.frequency.isEmpty() && latest != null && from == null && to == null) {
            rows.clear();
        } else {
            rows.removeIf(row -> from != null && date(row).isBefore(from));
            if (latest != null) {
                rows = rows.subList(Math.max(0, rows.size() - latest), rows.size());
            }
        }
        rows.removeIf(row -> to != null && date(row).isAfter(to));
        series.put("observations", new ArrayList<Object>(rows));
    }

    private String unread(Map<String, Object> computed, String applied, Transform request, List<Transform.Point> points) {
        Integer out = computed.get("periods_per_year") == null ? null : SeriesNotes.whole(computed.get("periods_per_year"));
        if (points.isEmpty() || out == null || applied.equals("moving_average")) {
            return null;
        }
        int months = request.lag(applied, out) * (12 / out);
        if (months == 0) {
            return null;
        }
        LocalDate first = points.stream().map(point -> point.day).min(LocalDate::compareTo).get();
        LocalDate reach = request.frequency.isEmpty() ? Transform.start(first, out) : first.withDayOfMonth(1);
        String cut = SeriesNotes.objects(computed.get("points")).stream().filter(point -> point.get("value") == null
                && Transform.start(Transform.shift(LocalDate.parse(Json.text(point.get("ref_date"))), -months), out)
                        .isBefore(reach)).map(point -> Json.text(point.get("period"))).collect(Collectors.joining(", "));
        return cut.isEmpty() ? null : w.say(
                "No change for " + cut + " (left null): the data read start at " + first + ", after the earlier period it is"
                        + " compared with.",
                "Aucune variation pour " + cut + " (laissée nulle) : les données lues commencent le " + first + ", après la"
                        + " période antérieure à laquelle elle se compare.");
    }

    private long toFetch(long latest, Transform request, List<Integer> perYear) {
        long needed = latest;
        LocalDate base = request.baseStart();
        LocalDate today = LocalDate.now(EASTERN);
        long months = base == null ? 0
                : Math.max(0, (today.getYear() - base.getYear()) * 12 + today.getMonthValue() - base.getMonthValue() + 1);
        for (Integer source : perYear) {
            needed = Math.max(needed, request.periodsNeeded(latest, source));
            if (!request.indexBase.isEmpty()) {
                needed = Math.max(needed, months * (source == null ? 366 : source) / 12 + 1);
            }
        }
        return needed;
    }

    /** Periods per year of each series; an occasional one's are read from its latest dates. */
    private List<Integer> perYear(Collection<Map<String, Object>> infos) {
        List<Long> unknown = infos.stream().filter(info -> OCCASIONAL.contains(SeriesNotes.whole(info.get("frequencyCode"))))
                .map(info -> (Long) info.get("vectorId")).collect(Collectors.toList());
        Map<Long, Integer> spacing = new HashMap<>();
        if (!unknown.isEmpty()) {
            try {
                SeriesNotes.objects(latest(unknown, SPACING_PERIODS).get("series"))
                        .forEach(series -> spacing.put(id(series), Transform.spacing(dates(rows(series)))));
            } catch (MapleStatsException error) {
                if (!error.code.equals(Words.NOT_FOUND)) {
                    throw error;
                }
            }
        }
        List<Integer> out = new ArrayList<>();
        infos.forEach(info -> out.add(PER_YEAR.getOrDefault(SeriesNotes.whole(info.get("frequencyCode")),
                spacing.get(info.get("vectorId")))));
        return out;
    }

    private String coverage(String fetched) {
        return w.say(
                "Computed by MapleStats from the published values (see each series' transformed.formula); " + fetched + " was"
                        + " fetched so the lag reaches back far enough, and only the requested window is returned.",
                "Calculé par MapleStats à partir des valeurs publiées (voir transformed.formula de chaque série) ; " + fetched
                        + " a été demandé pour que le décalage remonte assez loin, et seule la période demandée est renvoyée.");
    }

    // Tools ------------------------------------------------------------------------------------

    /** wds_get_data_from_vectors */
    Map<String, Object> vectorData(Map<String, Object> arguments) {
        Transform request = new Transform(arguments);
        request.check(w);
        List<Long> vectors = vectors(arguments);
        int latest = number(arguments, "latest_n", 12);
        if (!request.active()) {
            return described(latest(vectors, latest));
        }
        if (latest < 1) {
            throw w.fail(Words.INVALID, "Invalid input: latest_n must be 1 or more.",
                    "Entrée invalide : latest_n must be 1 or more.");
        }
        Map<Long, Map<String, Object>> infos = infos(vectors);
        long fetched = toFetch(latest, request, perYear(infos.values()));
        Map<String, Object> result = latest(vectors, fetched);
        SeriesNotes.objects(result.get("series"))
                .forEach(series -> compute(series, infos.get(id(series)), request, latest, null, null));
        Json.object(result.get("provenance")).put("coverage", coverage("latestN=" + fetched));
        return described(result);
    }

    /** wds_get_data_by_reference_period_range */
    Map<String, Object> rangeData(Map<String, Object> arguments) {
        Transform request = new Transform(arguments);
        request.check(w);
        List<Long> vectors = vectors(arguments);
        LocalDate start = day(arguments, "start_ref_period", false);
        LocalDate end = day(arguments, "end_ref_period", true);
        if (start.isAfter(end)) {
            throw w.fail(Words.INVALID,
                    "start_ref_period (" + start + ") is after end_ref_period (" + end + "); swap them.",
                    "start_ref_period (" + start + ") est postérieure à end_ref_period (" + end + ") ; inversez-les.");
        }
        Map<String, Object> result;
        if (!request.active()) {
            result = range(vectors, start, end);
        } else {
            Map<Long, Map<String, Object>> infos = infos(vectors);
            int months = 0;
            for (Integer source : perYear(infos.values())) {
                months = Math.max(months, request.extraMonths(request.outPerYear(source)));
            }
            LocalDate from = months == 0 ? start : Transform.shift(start, -months);
            LocalDate base = request.baseStart();
            from = base != null && base.isBefore(from) ? base : from;
            result = range(vectors, from, end);
            SeriesNotes.objects(result.get("series"))
                    .forEach(series -> compute(series, infos.get(id(series)), request, null, start, end));
            Json.object(result.get("provenance")).put("coverage", coverage(from + " to " + end));
        }
        return withNewerNote(described(result), end);
    }

    private Map<String, Object> withNewerNote(Map<String, Object> result, LocalDate end) {
        Map<String, Object> newest = null;
        for (Map<String, Object> series : SeriesNotes.objects(result.get("series"))) {
            Map<String, Object> context = Json.object(series.get("context"));
            String last = Json.text(context.get("last_period"));
            if (!last.isEmpty() && (newest == null || last.compareTo(Json.text(newest.get("last_period"))) > 0)) {
                newest = context;
            }
        }
        if (newest == null) {
            return result;
        }
        String released = Json.text(newest.get("table_release_time"));
        String note = Direct.newerNote(end, LocalDate.parse(Json.text(newest.get("last_period"))),
                w.french ? "latest_n à wds_get_data_from_vectors" : "latest_n to wds_get_data_from_vectors",
                released.substring(0, Math.min(10, released.length())), w);
        if (note != null) {
            Map<String, Object> provenance = Json.object(result.get("provenance"));
            provenance.put("limits", Words.join(note, Json.text(provenance.get("limits"))));
        }
        return result;
    }

    /** wds_get_data_from_cube_coord, by coordinate */
    Map<String, Object> coordinateData(Map<String, Object> arguments) {
        Transform request = new Transform(arguments);
        request.check(w);
        long table = table(arguments.get("product_id"));
        int latest = number(arguments, "latest_n", 12);
        List<String> coordinates = coordinates(arguments, latest);
        if (!request.active()) {
            return described(latest(table, coordinates, latest));
        }
        int code = SeriesNotes.whole(cube(table).get("frequencyCode"));
        List<Integer> perYear = new ArrayList<>();
        if (!OCCASIONAL.contains(code)) {
            perYear.add(PER_YEAR.get(code));
        } else {
            try {
                all(latest(table, coordinates, SPACING_PERIODS))
                        .forEach(series -> perYear.add(Transform.spacing(dates(rows(series)))));
            } catch (MapleStatsException error) {
                if (!error.code.equals(Words.NOT_FOUND)) {
                    throw error;
                }
                perYear.add(null);
            }
        }
        long fetched = toFetch(latest, request, perYear);
        Map<String, Object> result = latest(table, coordinates, fetched);
        List<Map<String, Object>> all = all(result);
        Map<Long, Map<String, Object>> infos = soft("", new ArrayList<>(),
                () -> infos(all.stream().map(Wds::id).collect(Collectors.toList())));
        all.forEach(series -> compute(series, infos == null ? null : infos.get(id(series)), request, latest, null, null));
        Json.object(result.get("provenance")).put("coverage", coverage("latestN=" + fetched));
        return described(result);
    }

    private static List<Map<String, Object>> all(Map<String, Object> result) {
        return result.get("series") == null ? List.of(result) : SeriesNotes.objects(result.get("series"));
    }

    private static String folded(Object text) {
        return Normalizer.normalize(Json.text(text).toLowerCase(Locale.ROOT), Normalizer.Form.NFKD).replaceAll("\\p{M}", "");
    }

    /** wds_get_cube_metadata */
    Map<String, Object> metadata(Map<String, Object> arguments) {
        long table = table(arguments.get("product_id"));
        int most = number(arguments, "member_limit", 100);
        int offset = number(arguments, "member_offset", 0);
        int mostNotes = number(arguments, "footnote_limit", 10);
        if (most < 1 || most > MOST_MEMBERS) {
            throw w.fail(Words.INVALID, "member_limit must be between 1 and " + MOST_MEMBERS + ".",
                    "member_limit doit être entre 1 et " + MOST_MEMBERS + ".");
        }
        if (offset < 0 || mostNotes < 0) {
            throw w.fail(Words.INVALID, "member_offset and footnote_limit must be 0 or more.",
                    "member_offset et footnote_limit doivent être 0 ou plus.");
        }
        Map<String, Object> cube = cube(table);
        List<Map<String, Object>> all = SeriesNotes.objects(cube.get("dimension"));
        Object asked = arguments.get("dimension");
        Integer wanted = asked == null ? null : position(asked, all);
        if (asked != null && (wanted == null
                || all.stream().noneMatch(d -> wanted == SeriesNotes.whole(d.get("dimensionPositionId"))))) {
            String listed = all.stream().map(d -> d.get("dimensionPositionId") + " ("
                    + Json.text(d.get(w.french ? "dimensionNameFr" : "dimensionNameEn")) + ")").collect(Collectors.joining(", "));
            throw w.fail(Words.INVALID,
                    "Table " + table + " has no dimension " + Json.text(asked) + "; its dimensions are " + listed + ".",
                    "Le tableau " + table + " n'a pas de dimension " + Json.text(asked) + "; ses dimensions : " + listed + ".");
        }
        Set<String> taken = new HashSet<>(TAKEN);
        Map<Integer, String> columns = new HashMap<>();
        all.stream().sorted((a, b) -> Integer.compare(SeriesNotes.whole(a.get("dimensionPositionId")),
                SeriesNotes.whole(b.get("dimensionPositionId")))).forEach(dimension -> {
                    String column = column(Json.text(dimension.get("dimensionNameEn")), taken);
                    taken.add(column);
                    columns.put(SeriesNotes.whole(dimension.get("dimensionPositionId")),
                            columns.isEmpty() ? "geography" : column);
                });

        List<String> words = Arrays.stream(folded(arguments.get("member_query")).trim().split("\\s+"))
                .filter(word -> !word.isEmpty()).collect(Collectors.toList());
        List<Object> dimensions = new ArrayList<>();
        List<String> cut = new ArrayList<>();
        for (Map<String, Object> dimension : all) {
            int position = SeriesNotes.whole(dimension.get("dimensionPositionId"));
            List<Map<String, Object>> members = SeriesNotes.objects(dimension.get("member"));
            List<Map<String, Object>> matched = List.of();
            List<Object> page = new ArrayList<>();
            if (wanted == null || wanted == position) {
                matched = members.stream().filter(m -> {
                    String names = folded(m.get("memberNameEn")) + " " + folded(m.get("memberNameFr"));
                    return words.stream().allMatch(names::contains);
                }).collect(Collectors.toList());
                matched.stream().skip(offset).limit(most).forEach(m -> page.add(Client.map(
                        "member_id", m.get("memberId"),
                        "parent_member_id", m.get("parentMemberId"),
                        "member_name_en", m.get("memberNameEn"),
                        "member_name_fr", m.get("memberNameFr"),
                        "classification_code", m.get("classificationCode"),
                        "geo_level", m.get("geoLevel"),
                        "terminated", SeriesNotes.whole(m.get("terminated")) != 0)));
                if (matched.size() > offset + page.size()) {
                    cut.add(w.say("dimension " + position + ": " + page.size() + " of " + matched.size() + " members",
                            "dimension " + position + " : " + page.size() + " des " + matched.size() + " membres"));
                }
            }
            Object hasUnit = dimension.get("hasUom");
            dimensions.add(Client.map(
                    "dimension_position_id", (long) position,
                    "dimension_name_en", dimension.get("dimensionNameEn"),
                    "dimension_name_fr", dimension.get("dimensionNameFr"),
                    "sql_column", columns.get(position),
                    "has_uom", hasUnit != null && !Boolean.FALSE.equals(hasUnit) && !Long.valueOf(0).equals(hasUnit),
                    "member_count", (long) members.size(),
                    "members_matched", (long) matched.size(),
                    "members", page));
        }

        // The service repeats a note under a new number for each member it applies to.
        Map<List<String>, Map<String, Object>> distinct = new LinkedHashMap<>();
        List<Map<String, Object>> footnotes = SeriesNotes.objects(cube.get("footnote"));
        for (Map<String, Object> note : footnotes) {
            List<String> key = List.of(Json.text(note.get("footnotesEn")), Json.text(note.get("footnotesFr")));
            if (distinct.containsKey(key)) {
                Json.array(distinct.get(key).get("same_text_ids")).add(note.get("footnoteId"));
            } else {
                distinct.put(key, Client.map("footnote_id", note.get("footnoteId"), "text_en", key.get(0), "text_fr", key.get(1),
                        "same_text_ids", new ArrayList<>()));
            }
        }
        if (distinct.size() > mostNotes) {
            cut.add(w.say("footnotes: " + mostNotes + " of " + distinct.size() + " distinct texts",
                    "notes de bas de page : " + mostNotes + " des " + distinct.size() + " textes distincts"));
        }
        String limits = cut.isEmpty() ? null : w.say(
                "truncated (" + String.join("; ", cut) + "); use dimension, member_query, member_limit/member_offset and"
                        + " footnote_limit to see more",
                "tronqué (" + String.join("; ", cut) + ") ; utilisez dimension, member_query, member_limit/member_offset et"
                        + " footnote_limit pour en voir plus");
        Map<String, Object> provenance = direct.provenance("statcan-wds", BASE + "getCubeMetadata", "statcan.wds.CubeMetadata",
                null, null, limits, w);
        Json.array(provenance.get("caveats")).add(w.say(
                "release_time is a table's latest release or revision, not when a reference period was first published:"
                        + " statcan_daily_search_archive gives a release's date.",
                "release_time est la dernière diffusion ou révision du tableau, pas la date où une période de référence a"
                        + " d'abord été publiée : statcan_daily_search_archive donne la date d'une diffusion."));
        return Client.map(
                "product_id", (long) SeriesNotes.whole(cube.get("productId")),
                "cansim_id", nullable(Json.text(cube.get("cansimId"))),
                "cube_title_en", cube.get("cubeTitleEn"),
                "cube_title_fr", cube.get("cubeTitleFr"),
                "cube_start_date", cube.get("cubeStartDate"),
                "cube_end_date", cube.get("cubeEndDate"),
                "frequency_code", (long) SeriesNotes.whole(cube.get("frequencyCode")),
                "n_series", cube.get("nbSeriesCube"),
                "n_datapoints", cube.get("nbDatapointsCube"),
                "release_time", cube.get("releaseTime"),
                "archive_status_en", Json.text(cube.get("archiveStatusEn")),
                "archive_status_fr", Json.text(cube.get("archiveStatusFr")),
                "subject_codes", Json.array(cube.get("subjectCode")),
                "survey_codes", Json.array(cube.get("surveyCode")),
                "footnotes", distinct.values().stream().limit(mostNotes).collect(Collectors.<Object>toList()),
                "footnote_count", (long) footnotes.size(),
                "dimensions", dimensions,
                "provenance", provenance);
    }

    private static Integer position(Object asked, List<Map<String, Object>> dimensions) {
        String text = Json.text(asked).trim();
        if (text.matches("[0-9]{1,4}")) {
            return Integer.valueOf(text);
        }
        List<Integer> found = dimensions.stream().filter(d -> text.equalsIgnoreCase(Json.text(d.get("dimensionNameEn")).trim())
                || text.equalsIgnoreCase(Json.text(d.get("dimensionNameFr")).trim()))
                .map(d -> SeriesNotes.whole(d.get("dimensionPositionId"))).collect(Collectors.toList());
        return found.size() == 1 && !text.isEmpty() ? found.get(0) : null;
    }

    private static String column(String name, Set<String> taken) {
        String column = name.trim().toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]+", "_").replaceAll("^_+|_+$", "");
        column = column.isEmpty() ? "dimension" : Character.isDigit(column.charAt(0)) ? "d_" + column : column;
        while (taken.contains(column)) {
            column += "_member";
        }
        return column;
    }
}
