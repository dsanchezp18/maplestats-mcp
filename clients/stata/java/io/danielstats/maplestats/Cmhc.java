package io.danielstats.maplestats;

import java.net.URLDecoder;
import java.net.URLEncoder;
import java.net.http.HttpResponse;
import java.nio.charset.Charset;
import java.nio.charset.StandardCharsets;
import java.text.Normalizer;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.function.UnaryOperator;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

/**
 * CMHC's Housing Market Information Portal, read straight from CMHC, by the rules of the MapleStats
 * server's modules/cmhc: its pages list the categories, breakdowns and places, and its own export
 * gives the figures.
 */
final class Cmhc {
    private static final String BASE = "https://www03.cmhc-schl.gc.ca/hmip-pimh/";
    private static final String COUNTRY = "Country";
    private static final String PROVINCE = "Province";
    private static final String METRO = "MetropolitanMajorArea";
    private static final String SERIES = "TIMESERIES";
    private static final String DWELLINGS = "dwelling_type_desc_en";

    private static final Map<String, String> PLACE_TYPES = placeTypes();
    private static final Map<String, String> PROVINCE_IDS = pairs(
            "NL 10 PE 11 NS 12 NB 13 QC 24 ON 35 MB 46 SK 47 AB 48 BC 59 YT 60 NT 61 NU 62");

    // No figure, or none that can be relied on; "-" says instead that there is nothing to count.
    private static final Set<String> SUPPRESSED = Set.of("**", "++", "n/a");
    private static final String NIL = "-";

    // Rents, prices, rates and durations, by the name of the category or column.
    private static final Pattern MEASURE = Pattern.compile("[$%]|\\bmonths\\b|\\bmois\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern NUMBER = Pattern.compile("[+-]?([0-9]+\\.?[0-9]*|\\.[0-9]+)");
    private static final Pattern MODEL = Pattern.compile("data-table-model=\"([^\"]*)\"");
    private static final Pattern TITLE = Pattern.compile("<title>(.*?)</title>", Pattern.CASE_INSENSITIVE | Pattern.DOTALL);

    // What its error 500 says when it knows no such table, category or place; any other is an outage.
    private static final Pattern NO_TABLE = Pattern.compile("Sequence contains no |geography id|GeographyType"
            + "|Object reference not set to an instance", Pattern.CASE_INSENSITIVE);

    // "October 2025", "1990 to 2025", "T1 1990 à T3 2026", at the start of the line under the title.
    private static final Pattern PERIOD = Pattern.compile(
            "^\\s*(?:(?<month1>\\p{L}+|[QT][1-4])\\s+)?(?<year1>\\d{4})"
                    + "(?:\\s+(?:to|à)\\s+(?:(?<month2>\\p{L}+|[QT][1-4])\\s+)?(?<year2>\\d{4}))?(?!\\d)",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);
    private static final Pattern MONTHLY = Pattern.compile("([a-z]+) (\\d{4})|(\\d{4}) ([a-z]+)");
    private static final List<String> MONTHS = List.of("January", "February", "March", "April", "May", "June", "July",
            "August", "September", "October", "November", "December");
    private static final List<String> MONTHS_FR = List.of("janvier", "février", "mars", "avril", "mai", "juin", "juillet",
            "août", "septembre", "octobre", "novembre", "décembre");
    private static final Map<String, Integer> PERIOD_MONTHS = periodMonths();
    private static final Map<String, Integer> MONTH_WORDS = monthWords();

    // Counts of what happened in a month, which add up over a year; compared with norm().
    private static final Set<String> FLOWS = Set.of(
            "new housing construction/starts actual", "new housing construction/completions",
            "new housing construction/absorbed units homeowner condo",
            "marche du neuf/mises en chantier d habitations donnees reelles", "marche du neuf/achevements",
            "marche du neuf/logements ecoules pour proprietaires absolues ou en copropriete");
    private static final Set<String> STARTS_ACTUAL =
            Set.of("starts actual", "mises en chantier d habitations donnees reelles");
    private static final Set<String> STARTS_SAAR = Set.of("starts saar", "mises en chantier d habitations dda");

    private final Publisher publisher;
    private final Direct direct;
    private final Words w;
    private final String base;

    Cmhc(Publisher publisher, Direct direct, Words w) {
        this.publisher = publisher;
        this.direct = direct;
        this.w = w;
        this.base = BASE + (w.french ? "fr" : "en") + "/";
    }

    private static Map<String, String> pairs(String text) {
        Map<String, String> out = new HashMap<>();
        String[] words = text.split(" ");
        for (int i = 0; i < words.length; i += 2) {
            out.put(words[i], words[i + 1]);
        }
        return out;
    }

    private static Map<String, String> placeTypes() {
        Map<String, String> out = new HashMap<>();
        List.of("country", "canada", "pays", "1").forEach(name -> out.put(name, COUNTRY));
        List.of("province", "territory", "territoire", "2").forEach(name -> out.put(name, PROVINCE));
        List.of("metropolitanmajorarea", "cma", "ca", "censusmetropolitanarea", "censusagglomeration", "metropolitanarea",
                "metropolitan", "metro", "centre", "center", "city", "rmr", "ville", "3").forEach(name -> out.put(name, METRO));
        return out;
    }

    private static Map<String, Integer> periodMonths() {
        Map<String, Integer> out = new HashMap<>();
        for (int month = 1; month <= 12; month++) {
            out.put(MONTHS.get(month - 1).toLowerCase(Locale.ROOT), month);
            out.put(MONTHS_FR.get(month - 1), month);
        }
        for (int quarter = 1; quarter <= 4; quarter++) {
            out.put("q" + quarter, 3 * quarter);
            out.put("t" + quarter, 3 * quarter);
        }
        return out;
    }

    private static Map<String, Integer> monthWords() {
        Map<String, Integer> out = new HashMap<>();
        String[] shorts = {"jan janv", "feb fev fevr", "mar", "apr avr", "may", "jun", "jul juil", "aug", "sep sept", "oct",
            "nov", "dec"};
        for (int month = 1; month <= 12; month++) {
            out.put(norm(MONTHS.get(month - 1)), month);
            out.put(norm(MONTHS_FR.get(month - 1)), month);
            for (String word : shorts[month - 1].split(" ")) {
                out.put(word, month);
            }
        }
        return out;
    }

    // Names ---------------------------------------------------------------------------------

    /** Lower case without accents, and single spaces for anything but letters and digits. */
    private static String norm(String text) {
        return Normalizer.normalize(text.toLowerCase(Locale.ROOT).replace("ß", "ss"), Normalizer.Form.NFKD)
                .replaceAll("\\p{M}+", "").replaceAll("[^0-9a-z]+", " ").trim();
    }

    /** norm() without a unit in parentheses or a plural s: "Vacancy Rate (%)" is "vacancy rate". */
    private static String loose(String text) {
        return Arrays.stream(norm(text.replaceAll("\\([^()]*\\)", "")).split(" ")).map(word -> word.replaceFirst("s$", ""))
                .collect(Collectors.joining(" "));
    }

    private static Set<String> words(String text) {
        return Arrays.stream(text.split(" ")).filter(word -> !word.isEmpty()).collect(Collectors.toSet());
    }

    private static boolean holdsWords(String text, String wanted) {
        return (" " + norm(text) + " ").contains(" " + wanted + " ");
    }

    private String require(Map<String, Object> arguments, String name, String otherwise) {
        String value = arguments.get(name) == null ? otherwise : Json.text(arguments.get(name)).trim();
        if (value.isEmpty()) {
            throw w.typed(Words.INVALID, name + " must not be empty.", name + " ne doit pas être vide.");
        }
        return value;
    }

    // Requests --------------------------------------------------------------------------------

    /** CMHC's answer to a category, place and breakdown that it does not know together. */
    private static boolean noTable(MapleStatsException error) {
        return error.getCause() instanceof IllegalStateException;
    }

    private byte[] ask(String address, String form, boolean categories) {
        HttpResponse<byte[]> response = publisher.send(address, "application/x-www-form-urlencoded", form, w);
        int status = response.statusCode();
        String what = address.replaceFirst("\\?.*", "");
        if (status == 200) {
            return response.body();
        }
        if (status == 500) {
            Matcher title = TITLE.matcher(text(response));
            String said = title.find() ? Html.unescape(title.group(1)).replaceAll("<[^>]+>", " ").trim().replaceAll("\\s+", " ") : "";
            if (!NO_TABLE.matcher(said).find()) {
                throw w.fail(Words.UNAVAILABLE, "CMHC's housing portal answered with an error (HTTP 500" + (said.isEmpty() ? "" : ": " + said)
                                + ").",
                        "Le portail de la SCHL a répondu par une erreur (HTTP 500" + (said.isEmpty() ? "" : " : " + said) + ").");
            }
            MapleStatsException none = w.typed(Words.NOT_FOUND,
                    what + ": HMIP has no matching table for this combination (" + said + ")." + (categories
                            ? " Category names must be HMIP's English ones: maplestats get cmhc_list_categories lists them." : ""),
                    what + " : le PIMH n'a aucun tableau pour cette combinaison (message de la source : " + said + ")."
                            + (categories ? " Avec lang='fr', les noms de catégories doivent être ceux du PIMH en français"
                                    + " (« Marché locatif primaire », et non « Primary Rental Market ») :"
                                    + " maplestats get cmhc_list_categories, lang(fr) les énumère." : ""));
            none.initCause(new IllegalStateException(said));
            throw none;
        }
        if (status == 404) {
            throw w.typed(Words.NOT_FOUND, what + ": not found.", what + " : introuvable.");
        }
        if (status == 400) {
            throw w.typed(Words.INVALID, what + ": rejected the request (HTTP 400).", what + " : requête refusée (HTTP 400).");
        }
        throw w.typed(Words.BAD_ANSWER, what + ": upstream returned HTTP " + status + ".",
                what + " : la source a renvoyé HTTP " + status + ".");
    }

    private static String text(HttpResponse<byte[]> response) {
        return new String(response.body(), StandardCharsets.UTF_8);
    }

    private String page(String path, Map<String, Object> parameters) {
        return new String(ask(base + path + Publisher.query(parameters), null, parameters.containsKey("CategoryLevel1")),
                StandardCharsets.UTF_8);
    }

    /** Names and values as a form sends them, which is also how the notes cite them. */
    private static String form(Map<String, Object> fields) {
        return fields.entrySet().stream().map(field -> plus(field.getKey()) + "=" + plus(Json.text(field.getValue())))
                .collect(Collectors.joining("&"));
    }

    private static String plus(String text) {
        return URLEncoder.encode(text, StandardCharsets.UTF_8).replace("*", "%2A").replace("%7E", "~");
    }

    /** The values in a link's address, by name in lower case. */
    private static Map<String, String> linkValues(String address) {
        Map<String, String> out = new HashMap<>();
        String query = address.contains("?") ? address.substring(address.indexOf('?') + 1).replaceFirst("#.*", "") : "";
        for (String part : query.split("&")) {
            String[] pair = part.split("=", 2);
            if (pair.length == 2 && !pair[1].isEmpty()) {
                out.putIfAbsent(pair[0].toLowerCase(Locale.ROOT), URLDecoder.decode(pair[1], StandardCharsets.UTF_8));
            }
        }
        return out;
    }

    private Map<String, Object> provenance(String address, String schema, String coverage, String limits) {
        return direct.provenance("cmhc", address, "cmhc." + schema, null, coverage, limits, w);
    }

    // Places ------------------------------------------------------------------------------------

    /** Each has id, name and type_code. */
    private List<Map<String, Object>> provinces() {
        return publisher.kept("provinces " + base, () -> {
            List<Map<String, Object>> out = new ArrayList<>();
            for (Html.Link link : Html.links(page("Navigation/ProvincesByCountry", Client.map("countryId", "1")))) {
                if (link.get("data-type").equals(PROVINCE) && !link.get("data-id").isEmpty()
                        && !link.get("data-type-code").isEmpty() && link.text.length() > 0) {
                    out.add(Client.map("id", link.get("data-id"), "name", link.text.toString(),
                            "type_code", link.get("data-type-code")));
                }
            }
            if (out.isEmpty()) {
                throw w.typed(Words.BAD_ANSWER,
                        "HMIP's province list held no province links (a[data-type=\"Province\"]); the page layout may have"
                                + " changed.",
                        "la liste des provinces du PIMH ne contenait aucun lien de province (a[data-type=\"Province\"]) ; la"
                                + " mise en page a peut-être changé.");
            }
            return out;
        });
    }

    private List<Map<String, Object>> areas(Map<String, Object> province) {
        String path = "Navigation/MetsByProvince/" + province.get("id");
        return publisher.kept("areas " + base + path, () -> {
            String page = page(path, Map.of());
            List<Map<String, Object>> out = new ArrayList<>();
            for (Html.Link link : Html.links(page)) {
                if (link.get("data-type").equals(METRO) && !link.get("data-id").isEmpty() && link.text.length() > 0) {
                    out.add(Client.map("id", link.get("data-id"), "name", link.text.toString(),
                            "province_id", province.get("id"), "province_name", province.get("name")));
                }
            }

            // A territory can have none, but its page then still holds the empty list.
            if (out.isEmpty() && !page.contains("MetropolitanMajorAreaContainer")) {
                throw w.typed(Words.BAD_ANSWER,
                        "HMIP's metropolitan area list for " + province.get("name") + " held neither areas nor its list"
                                + " container; the page layout may have changed or the site is down.",
                        "la liste des zones métropolitaines du PIMH pour " + province.get("name") + " ne contenait ni zones ni"
                                + " son conteneur ; la mise en page a peut-être changé ou le site est en panne.");
            }
            return out;
        });
    }

    private List<Map<String, Object>> allAreas() {
        List<Map<String, Object>> out = new ArrayList<>();
        provinces().forEach(province -> out.addAll(areas(province)));
        if (out.isEmpty()) {
            throw w.typed(Words.BAD_ANSWER,
                    "HMIP listed no metropolitan areas in any province (a[data-type=\"MetropolitanMajorArea\"]); the page"
                            + " layout may have changed.",
                    "le PIMH n'a énuméré aucune zone métropolitaine dans aucune province"
                            + " (a[data-type=\"MetropolitanMajorArea\"]) ; la mise en page a peut-être changé.");
        }
        return out;
    }

    /** The id of the one place with this name, or else with these words in its name. */
    private String pick(String name, List<Map<String, Object>> places, String kind, String kindFr) {
        String wanted = norm(name);
        Map<String, String> found = new LinkedHashMap<>();
        for (Map<String, Object> place : places) {
            if (norm(Json.text(place.get("name"))).equals(wanted)) {
                found.put(Json.text(place.get("id")), Json.text(place.get("name")));
            }
        }
        if (found.isEmpty() && !wanted.isEmpty()) {
            places.stream().filter(place -> holdsWords(Json.text(place.get("name")), wanted))
                    .forEach(place -> found.put(Json.text(place.get("id")), Json.text(place.get("name"))));
        }
        if (found.size() == 1) {
            return found.keySet().iterator().next();
        }
        String shown = Words.quote(name);
        if (found.isEmpty()) {
            throw w.typed(Words.INVALID,
                    "No " + kind + " named " + shown + ". Pass a numeric geography_id, or list the names with"
                            + " maplestats get cmhc_list_metropolitan_areas (cmhc_list_provinces for provinces).",
                    "aucune " + kindFr + " nommée " + shown + ". Passez un geography_id numérique, ou voyez les noms avec"
                            + " maplestats get cmhc_list_metropolitan_areas (cmhc_list_provinces pour les provinces).");
        }
        String all = found.entrySet().stream().sorted(Map.Entry.comparingByValue())
                .map(place -> place.getKey() + " (" + place.getValue() + ")").collect(Collectors.joining("; "));
        throw w.typed(Words.INVALID, shown + " matches more than one " + kind + ": " + all + ". Pass one of these ids.",
                shown + " correspond à plus d'une " + kindFr + " : " + all + ". Passez l'un de ces identifiants.");
    }

    private MapleStatsException noProvince(String id) {
        String known = provinces().stream().map(place -> place.get("id") + " (" + place.get("name") + ")")
                .collect(Collectors.joining(", "));
        return w.typed(Words.INVALID, "No province with id " + Words.quote(id) + "; province ids are " + known + ".",
                "aucune province avec l'identifiant " + Words.quote(id) + " ; les identifiants des provinces sont " + known
                        + ".");
    }

    private static boolean digits(String text) {
        return text.matches("[0-9]+");
    }

    /** CMHC's type and id of the place asked for. It answers an unknown id with Canada's figures. */
    private String[] place(Map<String, Object> arguments) {
        String type = require(arguments, "geography_type", COUNTRY);
        String id = require(arguments, "geography_id", "1");
        String kind = PLACE_TYPES.get(type.toLowerCase(Locale.ROOT).replaceAll("[\\s_-]+", ""));
        String shown = Words.quote(id);
        if (kind == null) {
            throw w.typed(Words.INVALID,
                    "geography_type " + Words.quote(type) + " is not one HMIP knows; use 'Country', 'Province' or"
                            + " 'MetropolitanMajorArea' (a CMA or other centre: 'CMA' also works).",
                    "geography_type " + Words.quote(type) + " n'est pas un type connu du PIMH ; utilisez 'Country', 'Province'"
                            + " ou 'MetropolitanMajorArea' (une RMR ou un autre centre : 'RMR' fonctionne aussi).");
        }
        if (kind.equals(COUNTRY)) {
            if (id.equals("1") || id.equalsIgnoreCase("canada")) {
                return new String[] {kind, "1"};
            }
            throw w.typed(Words.INVALID, "For geography_type 'Country' the id is '1' (Canada), got " + shown + ".",
                    "pour geography_type 'Country', l'identifiant est '1' (Canada), reçu " + shown + ".");
        }
        if (kind.equals(PROVINCE)) {
            String code = PROVINCE_IDS.getOrDefault(id.toUpperCase(Locale.ROOT), id);
            if (!digits(code)) {
                return new String[] {kind, pick(code, provinces(), "province", "province")};
            }
            if (provinces().stream().noneMatch(place -> code.equals(place.get("id")))) {
                throw noProvince(code);
            }
            return new String[] {kind, code};
        }
        if (!digits(id)) {
            return new String[] {kind, pick(id, allAreas(), "metropolitan area", "zone métropolitaine")};
        }
        for (Map<String, Object> province : provinces()) {
            if (areas(province).stream().anyMatch(area -> id.equals(area.get("id")))) {
                return new String[] {kind, id};
            }
        }
        throw w.typed(Words.INVALID,
                "No metropolitan area with id " + shown + ". maplestats get cmhc_list_metropolitan_areas lists them (with name='Toronto' to"
                        + " find one).",
                "aucune zone métropolitaine avec l'identifiant " + shown + ". maplestats get cmhc_list_metropolitan_areas les énumère (avec"
                        + " name='Toronto' pour en trouver une).");
    }

    Map<String, Object> listProvinces() {
        return Client.map("provinces", provinces(),
                "provenance", provenance(base + "Navigation/ProvincesByCountry?countryId=1", "ProvinceList", null, null));
    }

    Map<String, Object> listAreas(Map<String, Object> arguments) {
        String province = Json.text(arguments.get("province_id"));
        String name = Json.text(arguments.get("name")).trim();
        List<Map<String, Object>> chosen = provinces();
        if (!province.isEmpty()) {
            String id = digits(province.trim()) ? province.trim() : pick(province.trim(), chosen, "province", "province");
            chosen = chosen.stream().filter(place -> id.equals(place.get("id"))).collect(Collectors.toList());
            if (chosen.isEmpty()) {
                throw noProvince(province);
            }
        }
        List<Map<String, Object>> areas = new ArrayList<>();
        if (province.isEmpty()) {
            areas = allAreas();
        } else {
            areas.addAll(areas(chosen.get(0)));
        }
        Set<Object> foundIn = new HashSet<>();
        if (!name.isEmpty()) {
            areas.removeIf(area -> !holdsWords(Json.text(area.get("name")), norm(name)));
            areas.forEach(area -> foundIn.add(area.get("province_id")));
        }
        Object page = chosen.size() == 1 ? chosen.get(0).get("id") : foundIn.size() == 1 ? foundIn.iterator().next()
                : "{province_id}";
        return Client.map("geography_type", METRO, "areas", areas, "total_count", (long) areas.size(),
                "provenance", provenance(base + "Navigation/MetsByProvince/" + page, "MetroAreaList", null, null));
    }

    // Categories and breakdowns ----------------------------------------------------------------

    /** Each has category_level_1 and category_level_2. */
    private List<Map<String, Object>> categories(String[] place) {
        Map<String, Object> parameters = Client.map("geographyType", place[0], "geographyId", place[1]);
        return publisher.kept("categories " + base + parameters, () -> {
            Set<Map<String, Object>> out = new LinkedHashSet<>();
            for (Html.Link link : Html.links(page("TableMapChart", parameters))) {
                Map<String, String> values = linkValues(link.get("href"));
                if (link.get("data-category-link").equals("true") && values.containsKey("categorylevel1")
                        && values.containsKey("categorylevel2")) {
                    out.add(Client.map("category_level_1", values.get("categorylevel1"),
                            "category_level_2", values.get("categorylevel2")));
                }
            }
            if (out.isEmpty()) {
                String where = place[0] + " " + Words.quote(place[1]);
                throw w.typed(Words.BAD_ANSWER,
                        "HMIP's category page for " + where + " held no category links (a[data-category-link]); the page"
                                + " layout may have changed.",
                        "la page des catégories du PIMH pour " + where + " ne contenait aucun lien de catégorie"
                                + " (a[data-category-link]) ; la mise en page a peut-être changé.");
            }
            return new ArrayList<>(out);
        });
    }

    Map<String, Object> listCategories(Map<String, Object> arguments) {
        String[] place = place(arguments);
        List<Map<String, Object>> categories = categories(place);
        return Client.map("geography_type", place[0], "geography_id", place[1], "categories", categories,
                "total_count", (long) categories.size(), "provenance", provenance(base + "TableMapChart?"
                        + form(Client.map("geographyType", place[0], "geographyId", place[1])), "CategoryList", null, null));
    }

    /** The arguments with CMHC's own names for a category that it did not know, when only one fits. */
    private Map<String, Object> near(Map<String, Object> arguments, MapleStatsException unknown) {
        String first = require(arguments, "category_level_1", "");
        String second = require(arguments, "category_level_2", "");
        List<Map<String, Object>> listed = categories(place(arguments));
        if (listed.contains(Client.map("category_level_1", first, "category_level_2", second))) {
            throw unknown;
        }
        Set<String> firstWords = words(loose(first));
        Set<String> secondWords = words(loose(second));
        List<Map<String, Object>> fits = listed.stream()
                .filter(c -> loose(Json.text(c.get("category_level_2"))).equals(loose(second))
                        && words(loose(Json.text(c.get("category_level_1")))).containsAll(firstWords))
                .collect(Collectors.toList());
        if (fits.size() == 1) {
            Map<String, Object> out = new LinkedHashMap<>(arguments);
            out.putAll(fits.get(0));
            return out;
        }
        List<Map<String, Object>> sharing = listed.stream()
                .filter(c -> !Collections.disjoint(secondWords, words(loose(Json.text(c.get("category_level_2"))))))
                .collect(Collectors.toList());
        List<Map<String, Object>> both = sharing.stream()
                .filter(c -> !Collections.disjoint(firstWords, words(loose(Json.text(c.get("category_level_1"))))))
                .collect(Collectors.toList());
        List<Map<String, Object>> closest = !fits.isEmpty() ? fits : !both.isEmpty() ? both : sharing;
        String pairs = closest.stream().limit(8).map(c -> "(" + Words.quote(Json.text(c.get("category_level_1"))) + ", "
                + Words.quote(Json.text(c.get("category_level_2"))) + ")").collect(Collectors.joining("; "));
        String asked = "(" + Words.quote(first) + ", " + Words.quote(second) + ")";
        throw w.typed(Words.NOT_FOUND,
                "HMIP has no category " + asked + " at this geography. " + (pairs.isEmpty()
                        ? "maplestats get cmhc_list_categories lists the categories."
                        : "Closest (category_level_1, category_level_2): " + pairs + "."),
                "le PIMH n'a pas de catégorie " + asked + " à ce niveau géographique. " + (pairs.isEmpty()
                        ? "Voyez maplestats get cmhc_list_categories, lang(fr) : les noms doivent être ceux du PIMH en français."
                        : "Les plus proches (category_level_1, category_level_2) : " + pairs + "."));
    }

    private Map<String, Object> retried(Map<String, Object> arguments, UnaryOperator<Map<String, Object>> read) {
        try {
            return read.apply(arguments);
        } catch (MapleStatsException error) {
            if (!noTable(error)) {
                throw error;
            }
            return read.apply(near(arguments, error));
        }
    }

    Map<String, Object> tableOptions(Map<String, Object> arguments) {
        return retried(arguments, this::options);
    }

    /** "column" or "row", by the list that a breakdown's link is in, or null. */
    private static String breakdown(Html.Link link) {
        if (!link.listed) {
            return null;
        }
        String title = norm(link.heading);
        if (words(link.listClass).contains("last-of-type") || title.contains("display") || title.contains("affichage")) {
            return "row";
        }
        return title.startsWith("by") || title.startsWith("selon") ? "column" : null;
    }

    private Map<String, Object> options(Map<String, Object> arguments) {
        String first = require(arguments, "category_level_1", "");
        String second = require(arguments, "category_level_2", "");
        String[] place = place(arguments);
        Map<String, Object> parameters = Client.map("GeographyType", place[0], "GeographyId", place[1],
                "CategoryLevel1", first, "CategoryLevel2", second);
        List<Map<String, Object>> options = publisher.kept("options " + base + parameters, () -> {
            Map<List<String>, Map<String, Object>> out = new LinkedHashMap<>();
            for (Html.Link link : Html.links(page("TableMapChart/TableCategory", parameters))) {
                Map<String, String> values = linkValues(link.get("href"));
                String column = values.get("columnfield");
                String row = values.get("rowfield");
                if (link.get("href").contains("TableMatchingCriteria") && column != null && row != null) {
                    String label = link.text.length() == 0 ? column + "/" + row : link.text.toString();
                    String kind = breakdown(link);
                    out.putIfAbsent(Arrays.asList(column, row, kind), Client.map("label", label, "column_field", column,
                            "row_field", row, "breakdown", kind));
                }
            }
            if (out.isEmpty()) {
                String asked = "(" + Words.quote(first) + ", " + Words.quote(second) + ")";
                String where = place[0] + " " + Words.quote(place[1]);
                throw w.typed(Words.BAD_ANSWER,
                        "HMIP's page for category " + asked + " at " + where + " held no breakdown links"
                                + " (TableMatchingCriteria); the category may not exist at this geography, the page layout may"
                                + " have changed or the site is down. maplestats get cmhc_list_categories lists the categories of a geography.",
                        "la page du PIMH pour la catégorie " + asked + " au niveau " + where + " ne contenait aucun lien de"
                                + " répartition (TableMatchingCriteria) ; la catégorie n'existe peut-être pas pour cette"
                                + " géographie, la mise en page a peut-être changé ou le site est en panne."
                                + " maplestats get cmhc_list_categories énumère les catégories d'une géographie.");
            }
            return new ArrayList<>(out.values());
        });
        return Client.map("category_level_1", first, "category_level_2", second, "field_options", options,
                "provenance", provenance(base + "TableMapChart/TableCategory?" + form(parameters), "TableOptions", null, null));
    }

    // Column and row fields ----------------------------------------------------------------------

    private static boolean code(String value) {
        return digits(value) || value.equalsIgnoreCase(SERIES);
    }

    private String labels(List<Map<String, Object>> options, String kind) {
        Map<String, String> found = new LinkedHashMap<>();
        for (Map<String, Object> option : options) {
            if (option.get("breakdown") == null || option.get("breakdown").equals(kind)) {
                found.put(Json.text(option.get("label")), Json.text(option.get(kind + "_field")));
            }
        }
        return found.isEmpty() ? "-" : found.entrySet().stream().map(e -> e.getKey() + " (" + e.getValue() + ")")
                .collect(Collectors.joining(", "));
    }

    /** The code for a code or label of this table's own breakdowns. */
    private String field(String value, String kind, List<Map<String, Object>> options, String onlyColumn) {
        String attribute = kind + "_field";
        for (Map<String, Object> option : options) {
            if (Json.text(option.get(attribute)).equalsIgnoreCase(value)) {
                return Json.text(option.get(attribute));
            }
        }
        if (code(value)) {
            return value.toUpperCase(Locale.ROOT);
        }
        for (UnaryOperator<String> same : List.<UnaryOperator<String>>of(Cmhc::norm, Cmhc::loose)) {
            for (boolean own : new boolean[] {true, false}) {
                for (Map<String, Object> option : options) {
                    if (kind.equals(option.get("breakdown")) == own
                            && same.apply(Json.text(option.get("label"))).equals(same.apply(value))) {
                        return Json.text(option.get(attribute));
                    }
                }
            }
        }
        if (kind.equals("row") && Set.of("time series", "timeseries", "historical").contains(norm(value))
                && options.stream().anyMatch(option -> Json.text(option.get(attribute)).equalsIgnoreCase(SERIES))) {
            return SERIES;
        }
        String columns = onlyColumn == null ? labels(options, "column")
                : w.say("one column breakdown only, code " + onlyColumn + " (named in the table's title)",
                        "une seule répartition en colonnes, code " + onlyColumn + " (nommée dans le titre du tableau)");
        String rows = labels(options, "row");
        throw w.typed(Words.INVALID,
                Words.quote(value) + " is not a " + attribute + " code or label of this table. column_field accepts: " + columns
                        + ". row_field accepts: " + rows + ". Labels and codes come from maplestats get cmhc_get_table_options.",
                Words.quote(value) + " n'est ni un code ni un libellé de " + attribute + " pour ce tableau. column_field"
                        + " accepte : " + columns + ". row_field accepte : " + rows + ". Libellés et codes viennent de"
                        + " maplestats get cmhc_get_table_options.");
    }

    /** The codes of the column and the row, and a column label still to find in the table's name, or null. */
    private String[] fields(Map<String, Object> arguments, String column, String row) {
        if (code(column) && code(row)) {
            return new String[] {column.toUpperCase(Locale.ROOT), row.toUpperCase(Locale.ROOT), null};
        }
        List<Map<String, Object>> options = SeriesNotes.objects(tableOptions(arguments).get("field_options"));
        Set<String> columns = options.stream().map(option -> Json.text(option.get("column_field"))).collect(Collectors.toSet());
        boolean listed = options.stream().anyMatch(option -> "column".equals(option.get("breakdown")));
        String only = !listed && columns.size() == 1 ? columns.iterator().next() : null;
        String rowCode = field(row, "row", options, only);
        boolean known = columns.stream().anyMatch(column::equalsIgnoreCase)
                || options.stream().anyMatch(option -> norm(Json.text(option.get("label"))).equals(norm(column)));
        if (column.contains(" ") && !known && only != null) {
            return new String[] {only, rowCode, column};
        }
        return new String[] {field(column, "column", options, only), rowCode, null};
    }

    // Filters ------------------------------------------------------------------------------------

    /** Each has key, label and values. */
    private static List<Map<String, Object>> filters(Map<String, Object> model) {
        List<Map<String, Object>> out = new ArrayList<>();
        for (Object entry : Json.array(model.get("AvailableFilters"))) {
            Map<String, Object> filter = entry instanceof Map ? Json.object(entry) : Map.of();
            if (!Json.text(filter.get("Item1")).isEmpty() && filter.get("Item3") instanceof List
                    && !Json.array(filter.get("Item3")).isEmpty()) {
                out.add(Client.map("key", filter.get("Item1"), "label", filter.get("Item2"), "values",
                        Json.array(filter.get("Item3")).stream().map(Json::text).collect(Collectors.toList())));
            }
        }
        return out;
    }

    private static List<String> values(List<Map<String, Object>> filters, String key) {
        return filters.stream().filter(filter -> key.equals(filter.get("key"))).findFirst()
                .map(filter -> Json.array(filter.get("values")).stream().map(Json::text).collect(Collectors.toList()))
                .orElse(null);
    }

    /** The filters asked for, in the table's own spelling; refuses what it does not have. */
    private Map<String, String> chosen(Map<String, Object> asked, List<Map<String, Object>> filters, String what) {
        Map<String, String> out = new LinkedHashMap<>();
        asked.forEach((typed, value) -> {
            List<String> like = filters.stream().map(filter -> Json.text(filter.get("key")))
                    .filter(key -> (norm(key) + " ").startsWith(norm(typed) + " ")).collect(Collectors.toList());
            String key = values(filters, typed) == null && like.size() == 1 ? like.get(0) : typed;
            List<String> values = values(filters, key);
            String wanted = Json.text(value);
            List<String> same = values == null ? List.of()
                    : values.stream().filter(own -> norm(own).equals(norm(wanted))).collect(Collectors.toList());
            out.put(key, values != null && !values.contains(wanted) && same.size() == 1 ? same.get(0) : wanted);
        });
        out.forEach((key, value) -> {
            List<String> values = values(filters, key);
            if (values == null) {
                String keys = Words.quote(filters.stream().map(filter -> Json.text(filter.get("key"))).sorted()
                        .collect(Collectors.toList()));
                throw w.typed(Words.INVALID,
                        what + ": filter key " + Words.quote(key) + " is not available for this table (available: " + keys + ").",
                        what + " : la clé de filtre " + Words.quote(key) + " n'existe pas pour ce tableau (clés possibles : "
                                + keys + ").");
            }
            if (!values.contains(value)) {
                throw w.typed(Words.INVALID,
                        what + ": filter value " + Words.quote(value) + " is not valid for " + Words.quote(key)
                                + " (valid values: " + Words.quote(values) + ").",
                        what + " : la valeur de filtre " + Words.quote(value) + " n'est pas valide pour " + Words.quote(key)
                                + " (valeurs possibles : " + Words.quote(values) + ").");
            }
        });
        return out;
    }

    /** One line for each filter: the value applied, where it came from, and the others. */
    private List<String> filterNotes(Map<String, Object> applied, Set<String> defaults, List<Map<String, Object>> filters) {
        List<String> out = new ArrayList<>();
        for (Map<String, Object> filter : filters) {
            String key = Json.text(filter.get("key"));
            String value = applied.get(key) == null ? null : Json.text(applied.get(key));
            String label = Json.text(filter.get("label"));
            String name = label.isEmpty() ? key : label + " (" + key + ")";
            List<String> values = values(filters, key);
            List<String> rest = values.stream().filter(other -> !other.equals(value)).collect(Collectors.toList());
            String others = String.join(", ", rest);
            boolean both = key.equals(DWELLINGS) && "Row / Apartment".equals(value);
            String choice = both && rest.contains("Apartment") ? "Apartment" : (rest.isEmpty() ? values : rest).get(0);
            String example = "filters={\"" + key + "\": \"" + choice + "\"}";
            if (value == null) {
                String all = String.join(", ", values);
                out.add(w.say(name + ": no value applied; values: " + all + ".",
                        name + " : aucune valeur appliquée ; valeurs : " + all + "."));
            } else if (defaults.contains(key) && both) {
                out.add(w.say(
                        name + ": " + value + " (CMHC's default): row houses and apartments combined. A figure asked for"
                                + " apartments needs " + example + "; the values differ. Other values: " + others + ".",
                        name + " : " + value + " (valeur par défaut de la SCHL) : maisons en rangée et appartements réunis. Un"
                                + " chiffre demandé pour les appartements exige " + example + " ; les valeurs diffèrent. Autres"
                                + " valeurs : " + others + "."));
            } else if (defaults.contains(key)) {
                out.add(w.say(
                        name + ": " + value + " (CMHC's default, as filters did not set it). Other values: " + others
                                + "; pass e.g. " + example + ".",
                        name + " : " + value + " (valeur par défaut de la SCHL, filters ne la fixant pas). Autres valeurs : "
                                + others + " ; passez par ex. " + example + "."));
            } else {
                out.add(w.say(name + ": " + value + " (from filters). Other values: " + others + ".",
                        name + " : " + value + " (selon filters). Autres valeurs : " + others + "."));
            }
        }
        return out;
    }

    // The export ---------------------------------------------------------------------------------

    private static List<String> lines(String text) {
        List<String> out = new ArrayList<>(Arrays.asList(text.split("\r\n|\r|\n", -1)));
        if (out.get(out.size() - 1).isEmpty()) {
            out.remove(out.size() - 1);
        }
        return out;
    }

    private static List<String> cells(String line) {
        List<List<String>> rows = Download.Csv.rows(line);
        return rows.isEmpty() ? List.of("") : rows.get(0);
    }

    /** The lines of the export, or an error when CMHC answered with something else, such as a page. */
    private List<String> exportLines(byte[] body) {
        String start = new String(body, 0, Math.min(body.length, 2048), StandardCharsets.ISO_8859_1).strip()
                .toLowerCase(Locale.ROOT);
        if (start.startsWith("<") || List.of("<html", "<!doctype", "<head", "<body").stream().anyMatch(start::contains)) {
            throw w.typed(Words.BAD_ANSWER,
                    "HMIP answered the table export with an HTML page, not its CSV export: the portal may be down for"
                            + " maintenance or the session may have expired. Try again later.",
                    "le PIMH a répondu à l'export du tableau par une page HTML, non par son export CSV : le portail est"
                            + " peut-être en maintenance ou la session a expiré. Réessayez plus tard.");
        }
        String text = new String(body, Charset.forName("windows-1252"));
        if (text.indexOf('\uFFFD') >= 0) {
            throw w.typed(Words.BAD_ANSWER,
                    "HMIP's table export is not readable as cp1252 text, so it is not its CSV export.",
                    "l'export du tableau du PIMH n'est pas lisible en cp1252, ce n'est donc pas son export CSV.");
        }
        List<String> lines = lines(text);
        if (lines.size() < 3) {
            throw w.typed(Words.BAD_ANSWER,
                    "HMIP's CSV export was shorter than expected (missing header/data rows).",
                    "l'export CSV du PIMH est plus court que prévu (en-tête ou lignes de données absents).");
        }
        addLabelColumn(lines);
        List<String> header = cells(lines.get(2));
        if (!header.get(0).isBlank() || header.stream().allMatch(String::isBlank)) {
            throw w.typed(Words.BAD_ANSWER,
                    "HMIP's table export does not have the layout of its CSV export (title line, subtitle line, then a header"
                            + " row starting with an empty cell); the portal may be down or have changed.",
                    "l'export du tableau du PIMH n'a pas la forme de son export CSV (ligne de titre, ligne de sous-titre, puis"
                            + " une ligne d'en-tête qui commence par une cellule vide) ; le portail est peut-être en panne ou a"
                            + " changé.");
        }
        return lines;
    }

    /** Adds the empty column of row labels that CMHC leaves out of a table of one total row. */
    private static void addLabelColumn(List<String> lines) {
        if (lines.size() < 4 || !PERIOD.matcher(lines.get(1)).lookingAt()) {
            return;
        }
        List<String> header = cells(lines.get(2));
        if (header.get(0).isBlank() || !header.get(header.size() - 1).isBlank()) {
            return;
        }
        int end = 3;
        for (; end < lines.size() && !lines.get(end).isBlank(); end++) {
            List<String> row = cells(lines.get(end));
            if (row.size() != header.size() || !row.get(0).replaceAll("[,.]", "").matches("[0-9]+|-|\\*\\*")) {
                return;
            }
        }
        if (end > 3) {
            lines.subList(2, end).replaceAll(line -> "," + line);
        }
    }

    private Map<String, Object> cell(String raw, String rawFlag, boolean measure) {
        String value = raw.strip();
        String flag = rawFlag.strip().isEmpty() ? null : rawFlag.strip();
        if (SUPPRESSED.contains(value) || value.equals(NIL) && measure) {
            return Client.map("value", null, "flag", value);
        }
        if (value.equals(NIL)) {
            return Client.map("value", 0.0, "flag", flag);
        }
        if (value.isEmpty()) {
            return Client.map("value", null, "flag", flag);
        }

        // French: a decimal comma, and a space between thousands.
        String number = w.french ? value.replaceAll("[ \u00a0\u202f]", "").replace(',', '.') : value.replace(",", "");
        return NUMBER.matcher(number).matches() ? Client.map("value", Double.valueOf(number), "flag", flag)
                : Client.map("value", null, "flag", flag == null ? value : flag);
    }

    /** Puts the columns, rows and notes of the export in `out`. */
    private void read(List<String> lines, String totalLabel, String category, Map<String, Object> out) {
        List<List<String>> table = Download.Csv.rows(String.join("\n", lines.subList(2, lines.size())));
        List<String> header = table.get(0);

        // A column without a name after one with a name holds the quality codes of that one.
        Map<Integer, Integer> columns = new LinkedHashMap<>();
        for (int i = 0; i < header.size(); i++) {
            if (!header.get(i).isBlank()) {
                columns.put(i, i + 1 < header.size() && header.get(i + 1).isBlank() ? i + 1 : -1);
            }
        }
        List<Map<String, Object>> rows = new ArrayList<>();
        List<String> notes = new ArrayList<>();
        boolean past = false;
        for (List<String> row : table.subList(1, table.size())) {
            if (row.stream().allMatch(String::isBlank)) {
                past = true;
            } else if (past) {
                notes.add(row.stream().map(String::strip).filter(cell -> !cell.isEmpty()).collect(Collectors.joining(", ")));
            } else {
                Map<String, Object> values = new LinkedHashMap<>();
                columns.forEach((at, flagAt) -> {
                    String name = header.get(at).strip();
                    boolean measure = MEASURE.matcher(category).find() || MEASURE.matcher(name).find();
                    values.put(name, cell(at < row.size() ? row.get(at) : "",
                            flagAt >= 0 && flagAt < row.size() ? row.get(flagAt) : "", measure));
                });

                // The last row of a breakdown, without a label, is the total of the place asked for.
                String label = row.get(0).strip();
                rows.add(Client.map("period", label.isEmpty() ? totalLabel : label, "values", values));
            }
        }
        out.put("columns", columns.keySet().stream().map(at -> header.get(at).strip()).collect(Collectors.toList()));
        out.put("rows", rows);
        out.put("notes", notes);
    }

    /** The period that the line under the title begins with, and the first day of its last month; null for none. */
    private static String[] period(String line) {
        Matcher found = PERIOD.matcher(line);
        if (!found.lookingAt()) {
            return new String[] {null, null};
        }
        String first = found.group("month1");
        String second = found.group("month2");
        for (String month : Arrays.asList(first, second)) {
            if (month != null && !PERIOD_MONTHS.containsKey(month.toLowerCase(Locale.ROOT))) {
                return new String[] {null, null};
            }
        }
        boolean range = found.group("year2") != null;
        String month = range ? second : first;
        return new String[] {found.group().strip(), month == null ? null : String.format(Locale.ROOT, "%s-%02d-01T00:00:00Z",
                found.group(range ? "year2" : "year1"), PERIOD_MONTHS.get(month.toLowerCase(Locale.ROOT)))};
    }

    /** The form fields for a past edition of a breakdown, among those the table has. */
    private Map<String, Object> edition(Map<String, Object> model, long year, Long month) {
        TreeMap<Long, TreeSet<Long>> held = new TreeMap<>();
        for (Object entry : Json.array(model.get("AvailableTimePeriods"))) {
            Map<String, Object> time = entry instanceof Map ? Json.object(entry) : Map.of();
            if (time.get("Year") instanceof Long && time.get("Month") instanceof Long && (Long) time.get("Year") != 0
                    && (Long) time.get("Month") != 0) {
                held.computeIfAbsent((Long) time.get("Year"), y -> new TreeSet<>()).add((Long) time.get("Month"));
            }
        }
        TreeSet<Long> months = held.getOrDefault(year, new TreeSet<>());
        if (months.isEmpty() || month != null && !months.contains(month)) {
            String asked = "year=" + year + ", month=" + (month == null ? "None" : month);
            String en = !months.isEmpty() ? "months of " + year + ": " + months
                    : held.isEmpty() ? "no period list" : "years: " + held.firstKey() + " to " + held.lastKey();
            String fr = !months.isEmpty() ? "mois de " + year + " : " + months
                    : held.isEmpty() ? "aucune liste" : "années : " + held.firstKey() + " à " + held.lastKey();
            throw w.typed(Words.INVALID, "This table has no edition for " + asked + "; it has " + en + ".",
                    "Ce tableau n'a pas d'édition pour " + asked + " ; il a " + fr + ".");
        }
        return Client.map("ForTimePeriod.Year", "" + year, "ForTimePeriod.Month", "" + (month == null ? months.last() : month));
    }

    // Totals of months ---------------------------------------------------------------------------

    private void checkAggregate(String aggregate, String first, String second, String row) {
        if (aggregate == null) {
            return;
        }
        if (!FLOWS.contains(norm(first) + "/" + norm(second))) {
            throw w.typed(Words.INVALID,
                    "aggregate sums monthly flows only (New Housing Construction: Starts (Actual), Completions, Absorbed"
                            + " Units); " + Words.quote(second) + " is a stock, rate, price or survey value that must not be"
                            + " summed. Leave aggregate unset.",
                    "aggregate n'additionne que des flux mensuels (Marché du neuf : mises en chantier (données réelles),"
                            + " achèvements, logements écoulés) ; " + Words.quote(second) + " est un stock, un taux, un prix ou"
                            + " une valeur d'enquête qui ne s'additionne pas. Laissez aggregate vide.");
        }
        if (!row.equals(SERIES)) {
            throw w.typed(Words.INVALID,
                    "aggregate needs a monthly time series: pass row_field='TIMESERIES' (Historical Time Periods).",
                    "aggregate demande une série chronologique mensuelle : passez row_field='TIMESERIES' (Données"
                            + " chronologiques).");
        }
    }

    /** The year and month of "Jan 1990" or "1990 janvier", or null. */
    private static int[] month(Map<String, Object> row) {
        Matcher found = MONTHLY.matcher(norm(Json.text(row.get("period"))));
        if (!found.matches()) {
            return null;
        }
        Integer month = MONTH_WORDS.get(found.group(1) != null ? found.group(1) : found.group(4));
        return month == null ? null
                : new int[] {Integer.parseInt(found.group(2) != null ? found.group(2) : found.group(3)), month};
    }

    private static Map<String, Object> sum(List<Map<String, Object>> cells) {
        double total = 0;
        for (Map<String, Object> cell : cells) {
            if (cell.get("value") == null) {
                return Client.map("value", null, "flag", Json.text(cell.get("flag")).isEmpty() ? "**" : cell.get("flag"));
            }
            total += (Double) cell.get("value");
        }
        return Client.map("value", total, "flag", null);
    }

    /** Years, or January to the latest month of every year; leaves the note about them in `out`. */
    private List<Map<String, Object>> totals(List<Map<String, Object>> rows, List<Object> columns, boolean annual,
            Map<String, Object> out) {
        TreeMap<Integer, Map<Integer, Map<String, Object>>> years = new TreeMap<>();
        for (Map<String, Object> row : rows) {
            int[] month = month(row);
            years.computeIfAbsent(month[0], year -> new HashMap<>()).put(month[1], row);
        }
        int last = annual ? 12 : Collections.max(years.lastEntry().getValue().keySet());
        List<String> names = w.french ? MONTHS_FR : MONTHS;
        String window = w.say(names.get(0) + " to " + names.get(last - 1), names.get(0) + " à " + names.get(last - 1));
        List<Map<String, Object>> summed = new ArrayList<>();
        List<String> left = new ArrayList<>();
        years.forEach((year, months) -> {
            List<Map<String, Object>> cells = new ArrayList<>();
            for (int month = 1; month <= last; month++) {
                if (!months.containsKey(month)) {
                    left.add("" + year);
                    return;
                }
                cells.add(Json.object(months.get(month).get("values")));
            }
            Map<String, Object> values = new LinkedHashMap<>();
            for (Object column : columns) {
                values.put(Json.text(column),
                        sum(cells.stream().map(c -> Json.object(c.get(column))).collect(Collectors.toList())));
            }
            summed.add(Client.map("period", annual ? "" + year : window + " " + year, "values", values));
        });
        String note = w.say(
                (annual ? "Annual totals" : "Year-to-date totals (" + window + ")")
                        + " summed by MapleStats from CMHC's monthly values; CMHC did not publish these rows in this form.",
                (annual ? "Totaux annuels" : "Cumuls annuels (" + window + ")")
                        + " additionnés par MapleStats à partir des valeurs mensuelles de la SCHL ; la SCHL n'a pas publié ces"
                        + " lignes sous cette forme.");
        if (!left.isEmpty()) {
            String all = String.join(", ", left);
            note += w.say(" Left out as incomplete: " + all + (annual ? " (aggregate='ytd' covers the latest year)." : "."),
                    " Années incomplètes exclues : " + all + (annual ? " (aggregate='ytd' couvre la dernière année)." : "."));
        }
        out.put("aggregation_note", note);
        return summed;
    }

    /** Which centres a table of construction covers, by its own title, or null. */
    private String coverage(String table, String category, String kind, String column, String row) {
        if (kind.equals(METRO)) {
            return null;
        }
        String name = norm(table);
        List<String> notes = new ArrayList<>();
        boolean actual = STARTS_ACTUAL.contains(norm(category));
        if (name.contains("at least 10 000 people") || name.contains("au moins 10 000 habitants")) {
            notes.add(w.say("Covers centres of 10,000 people or more only, not all areas.",
                    "Ne couvre que les centres de 10 000 habitants ou plus, et non toutes les régions.")
                    + (!actual && !STARTS_SAAR.contains(norm(category)) ? "" : w.say(
                            " Starts in all areas: StatCan tables 34-10-0158 (monthly, seasonally adjusted at annual rates) and"
                                    + " 34-10-0135 (quarterly).",
                            " Mises en chantier dans toutes les régions : tableaux 34-10-0158 (mensuel, désaisonnalisé au taux"
                                    + " annuel) et 34-10-0135 (trimestriel) de Statistique Canada.")));
        } else if (name.contains("urbaines et regions rurales confondues")) {
            notes.add(w.say("Covers all areas, urban and rural.", "Couvre toutes les régions, urbaines et rurales."));
        }
        if (actual && column.equals("1") && row.equals(SERIES)) {
            notes.add(w.say(
                    "CMHC's French portal (lang='fr') answers this request with another table: quarterly, all areas.",
                    "Le portail anglais de la SCHL (lang='en') répond à cette demande par un autre tableau : mensuel, centres"
                            + " de 10 000 habitants ou plus."));
        }
        return notes.isEmpty() ? null : String.join(" ", notes);
    }

    // The table ------------------------------------------------------------------------------------

    Map<String, Object> tableData(Map<String, Object> arguments) {
        return retried(arguments, this::data);
    }

    private Map<String, Object> model(String page) {
        Matcher found = MODEL.matcher(page);
        if (!found.find()) {
            throw w.typed(Words.NOT_FOUND,
                    "HMIP returned no resolvable table for this category/geography/field combination.",
                    "le PIMH n'a renvoyé aucun tableau pour cette combinaison de catégorie, de géographie et de champs.");
        }
        try {
            return Json.object(Json.parse(Html.unescape(found.group(1))));
        } catch (IllegalArgumentException error) {
            throw w.typed(Words.BAD_ANSWER, "HMIP's embedded table model was not valid JSON.",
                    "le modèle de tableau intégré du PIMH n'était pas du JSON valide.");
        }
    }

    private Map<String, Object> data(Map<String, Object> arguments) {
        String first = require(arguments, "category_level_1", "");
        String second = require(arguments, "category_level_2", "");
        String askedColumn = require(arguments, "column_field", "");
        String askedRow = require(arguments, "row_field", "");
        String[] place = place(arguments);
        String[] fields = fields(arguments, askedColumn, askedRow);
        String column = fields[0];
        String row = fields[1];
        String aggregate = (String) arguments.get("aggregate");
        checkAggregate(aggregate, first, second, row);
        Long year = (Long) arguments.get("year");
        Long month = (Long) arguments.get("month");
        if ((year != null || month != null) && (year == null || row.equals(SERIES))) {
            throw w.typed(Words.INVALID,
                    "year (with an optional month) picks the edition of a breakdown table; a time series"
                            + " (row_field='TIMESERIES') already holds every period. Pass both only for a breakdown, and never"
                            + " month alone.",
                    "year (avec month au besoin) choisit l'édition d'un tableau de répartition ; une série chronologique"
                            + " (row_field='TIMESERIES') contient déjà toutes les périodes. Ne les passez que pour une"
                            + " répartition, et jamais month seul.");
        }

        // CMHC's page names the table, its filters and its editions; its export then gives the figures.
        Map<String, Object> match = Client.map("GeographyType", place[0], "GeographyId", place[1], "CategoryLevel1", first,
                "CategoryLevel2", second, "ColumnField", column, "RowField", row);
        Map<String, Object> model = model(page("TableMapChart/TableMatchingCriteria", match));
        String id = Json.text(model.get("TableId"));
        if (id.isEmpty() || model.get("GeographyTypeId") == null) {
            String asked = "(" + Words.quote(first) + ", " + Words.quote(second) + ")";
            String by = "column_field=" + Words.quote(column) + ", row_field=" + Words.quote(row) + ".";
            throw w.typed(Words.NOT_FOUND, "HMIP resolved no TableId for category " + asked + " with " + by,
                    "le PIMH n'a trouvé aucun TableId pour la catégorie " + asked + " avec " + by);
        }
        List<Map<String, Object>> filters = filters(model);
        Map<String, String> chosen = chosen(arguments.get("filters") == null ? Map.of() : Json.object(arguments.get("filters")),
                filters, "get_table_data(" + Words.quote(first) + ", " + Words.quote(second) + ")");
        Map<String, Object> export = Client.map("TableId", id, "GeographyId", place[1],
                "GeographyTypeId", Json.text(model.get("GeographyTypeId")), "exportType", "csv");
        chosen.forEach((key, value) -> {
            int i = (export.size() - 4) / 2;
            export.put("AppliedFilters[" + i + "].Key", key);
            export.put("AppliedFilters[" + i + "].Value", value);
        });
        if (year != null) {
            export.putAll(edition(model, year, month));
        }
        String exportAddress = base + "TableMapChart/ExportTable";
        List<String> lines = exportLines(ask(exportAddress, form(export), false));

        // CMHC spells it "Geograghy".
        String geography = Json.text(model.get("GeograghyName"));
        String name = Json.text(model.get("TableName")).strip();
        Map<String, Object> read = new LinkedHashMap<>();
        read(lines, geography.isEmpty() ? "Total" : geography, second, read);
        checkColumn(fields[2], name, column);
        String[] period = period(lines.get(1));
        if (year != null && (period[0] == null || !period[0].contains("" + year))) {
            String said = period[0] == null ? "None" : Words.quote(period[0]);
            throw w.typed(Words.BAD_ANSWER, "HMIP answered " + said + " when asked for " + year + ".",
                    "le PIMH a répondu " + said + " à une demande pour " + year + ".");
        }

        Map<String, Object> defaults = new LinkedHashMap<>();
        for (Object entry : Json.array(model.get("AppliedFilters"))) {
            Map<String, Object> filter = entry instanceof Map ? Json.object(entry) : Map.of();
            String key = Json.text(filter.get("Key"));
            if (!key.isEmpty() && filter.get("Value") != null && !chosen.containsKey(key)
                    && (filters.isEmpty() || values(filters, key) != null)) {
                defaults.put(key, Json.text(filter.get("Value")));
            }
        }
        Map<String, Object> applied = new LinkedHashMap<>(defaults);
        applied.putAll(chosen);
        String dwellings = applied.entrySet().stream().filter(filter -> filter.getKey().startsWith("dwelling_type"))
                .map(filter -> Json.text(filter.getValue())).findFirst().orElse(null);

        String coverage = coverage(name, second, place[0], column, row);
        List<Map<String, Object>> rows = SeriesNotes.objects(read.get("rows"));
        if (aggregate != null) {
            List<String> others = rows.stream().filter(r -> month(r) == null).map(r -> Json.text(r.get("period"))).limit(3)
                    .collect(Collectors.toList());
            if (!others.isEmpty() || rows.isEmpty()) {
                String more = coverage == null ? "" : " " + coverage;
                throw w.typed(Words.INVALID,
                        "aggregate needs monthly rows; this table's periods include " + Words.quote(others)
                                + ". Leave aggregate unset." + more,
                        "aggregate demande des lignes mensuelles ; les périodes de ce tableau comprennent "
                                + Words.quote(others) + ". Laissez aggregate vide." + more);
            }
            rows = totals(rows, Json.array(read.get("columns")), aggregate.equals("annual"), read);
            read.computeIfPresent("aggregation_note", (key, note) -> coverage == null ? note : note + " " + coverage);
        }
        Object note = read.get("aggregation_note");
        String matchAddress = base + "TableMapChart/TableMatchingCriteria?" + form(match);
        Map<String, Object> provenance = provenance(exportAddress, "TableDataResult", note == null ? coverage : Json.text(note),
                w.say("Request: GET " + matchAddress + " to resolve the table, then POST " + exportAddress + " with form fields "
                                + form(export) + ".",
                        "Requête : GET " + matchAddress + " pour trouver le tableau, puis POST " + exportAddress
                                + " avec les champs de formulaire " + form(export) + "."));
        provenance.put("as_of", period[1]);
        return Client.map("table_id", id, "table_name", name, "geography_name", geography, "dwelling_type", dwellings,
                "reference_period", period[0], "citation", citation(id, name, geography, period[0], dwellings),
                "category_level_1", first, "category_level_2", second, "column_field", column, "row_field", row,
                "columns", read.get("columns"), "rows", rows, "provenance", provenance, "notes", read.get("notes"),
                "available_filters", filters, "applied_filters", applied, "default_filters", defaults,
                "filter_notes", filterNotes(applied, defaults.keySet(), filters), "aggregate", aggregate,
                "aggregation_note", note, "flag_legend", legend(rows));
    }

    /** Refuses a label that does not name the one column breakdown that the table has. */
    private void checkColumn(String label, String table, String column) {
        if (label != null && !norm(table).contains(norm(label))) {
            throw w.typed(Words.INVALID,
                    "column_field " + Words.quote(label) + " does not name this table's only column breakdown (code " + column
                            + "): the table is " + Words.quote(table) + ". Pass column_field=" + Words.quote(column) + ".",
                    "column_field " + Words.quote(label) + " ne nomme pas la seule répartition en colonnes de ce tableau (code "
                            + column + ") : le tableau est " + Words.quote(table) + ". Passez column_field="
                            + Words.quote(column) + ".");
        }
    }

    private String citation(String id, String name, String geography, String period, String dwellings) {
        return Arrays.asList(
                w.say("Canada Mortgage and Housing Corporation (CMHC), Housing Market Information Portal",
                        "Société canadienne d'hypothèques et de logement (SCHL), Portail de l'information sur le marché de"
                                + " l'habitation"),
                w.say("table " + id, "tableau " + id), name,
                dwellings == null ? "" : w.say("dwelling type: " + dwellings, "type de logement : " + dwellings), geography,
                period == null ? w.say("reference period not stated", "période de référence non indiquée") : period)
                .stream().filter(part -> !part.isEmpty()).collect(Collectors.joining(", ")) + ".";
    }

    /** What each quality code in the rows means, in CMHC's order. */
    private Map<String, Object> legend(List<Map<String, Object>> rows) {
        Set<Object> present = new HashSet<>();
        for (Map<String, Object> row : rows) {
            Collection<Object> cells = Json.object(row.get("values")).values();
            cells.forEach(cell -> present.add(Json.object(cell).get("flag")));
        }
        Map<String, Object> out = new LinkedHashMap<>();
        direct.rule("flags").forEach((code, meaning) -> {
            if (present.contains(code)) {
                out.put(code, Json.object(meaning).get(w.french ? "fr" : "en"));
            }
        });
        return out;
    }

    /** CMHC's methodology, from the text that the package holds. */
    Map<String, Object> methodology(Map<String, Object> arguments) {
        String survey = arguments.get("survey") == null ? "rental_market" : Json.text(arguments.get("survey"));
        Map<String, Object> out =
                new LinkedHashMap<>(Json.object(direct.rule("methodology").get(survey + (w.french ? " fr" : " en"))));
        Map<String, Object> provenance = new LinkedHashMap<>(Json.object(out.get("provenance")));
        provenance.put("queried_at", Instant.now().truncatedTo(ChronoUnit.MICROS).toString());
        out.put("provenance", provenance);
        return out;
    }
}
