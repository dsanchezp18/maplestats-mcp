package io.danielstats.maplestats;

import com.stata.sfi.Characteristic;
import com.stata.sfi.Data;
import com.stata.sfi.LabelValue;
import com.stata.sfi.SFIToolkit;
import com.stata.sfi.ValueLabel;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

/** What maplestats pumf calls: the lists of surveys, and the loading of their files. */
public final class PumfCommands {
    private PumfCommands() {}

    private static String local(String name) {
        return StataMain.local(name);
    }

    private static MapleStatsException syntax(String english, String french) {
        return new MapleStatsException(MapleStatsException.SYNTAX, Text.of(english, french));
    }

    // The lists -----------------------------------------------------------------

    /** maplestats pumf, and pumf search, list and describe. */
    public static int show(String[] args) {
        return StataMain.guarded(() -> {
            String action = local("action");
            String words = Options.unquote(local("words")).trim();
            List<String> names = new ArrayList<>();
            if (action.equals("list") && !words.isEmpty()) {
                releases(Pumf.survey(words));
                names.add(words.toLowerCase(java.util.Locale.ROOT));
            } else if (action.equals("describe")) {
                describe(Pumf.survey(words));
                names.add(words.toLowerCase(java.util.Locale.ROOT));
            } else {
                list(words, names);
            }
            StataMain.result("ms_surveys", String.join(" ", names));
        });
    }

    private static boolean matches(Map<String, Object> survey, String words) {
        String text = Json.write(Client.map("a", survey.get("name"), "b", survey.get("en"), "c", survey.get("fr"),
                "g", survey.get("words"), "d", survey.get("catalogue"), "e", survey.get("files"),
                "f", Json.array(survey.get("releases")).stream().map(Json::object)
                        .map(release -> release.get("topic_en") + " " + release.get("topic_fr")).collect(Collectors.toList())))
                .toLowerCase(java.util.Locale.ROOT);
        return List.of(words.toLowerCase(java.util.Locale.ROOT).split("\\s+")).stream().allMatch(text::contains);
    }

    private static void list(String words, List<String> names) {
        List<Map<String, Object>> others = new ArrayList<>();
        for (Map<String, Object> survey : Pumf.surveys()) {
            if (matches(survey, words)) {
                names.add(Json.text(survey.get("name")));
            }
        }
        for (Map<String, Object> other : Pumf.others()) {
            if (matches(other, words)) {
                others.add(other);
            }
        }
        if (names.isEmpty() && others.isEmpty()) {
            StataMain.paragraph(0, Text.of("No survey in the list has: ", "Aucune enquête de la liste n'a : ") + StataMain.plain(words));
            StataMain.command("maplestats pumf" + StataMain.asked(","), true);
            return;
        }
        if (!names.isEmpty()) {
            SFIToolkit.displayln("");
            SFIToolkit.displayln("{txt}" + Text.of("Public use microdata files, one record for each person, household or trip",
                    "Fichiers de microdonnées à grande diffusion, un enregistrement par personne, ménage ou voyage"));
            for (String name : names) {
                Map<String, Object> survey = Pumf.survey(name);
                SFIToolkit.displayln("  {stata maplestats pumf list " + name + StataMain.asked(",") + ":" + name + "}{col 13}{txt}"
                        + StataMain.plain(Pumf.title(survey)) + " {res}(" + years(survey) + ")");
            }
        }
        if (!others.isEmpty()) {
            SFIToolkit.displayln("");
            StataMain.paragraph(0, Text.of("Known, and not loaded by maplestats yet: ", "Connues, et pas encore chargées par maplestats : ")
                    + others.stream().map(other -> "{browse \"" + other.get("page") + "\":" + other.get("name") + "} ("
                            + StataMain.plain(Pumf.title(other)) + ")").collect(Collectors.joining(", ")));
        }
        if (!names.isEmpty()) {
            SFIToolkit.displayln("");
            StataMain.paragraph(0, Text.of("Load the latest release, or one year:", "Charger la version la plus récente, ou une année :"));
            StataMain.command("maplestats pumf " + names.get(0) + Text.of(", clear", ", clear") + StataMain.asked(""), false);
            StataMain.command("maplestats pumf " + names.get(0) + ", year(" + lastYear(Pumf.survey(names.get(0))) + ") clear"
                    + StataMain.asked(""), false);
        }
    }

    private static String years(Map<String, Object> survey) {
        Set<Integer> years = new java.util.TreeSet<>();
        Json.array(survey.get("releases")).forEach(release -> years.add(((Long) Json.object(release).get("year")).intValue()));
        return spans(new ArrayList<>(years)) + (survey.containsKey("monthly") ? "+, " + Text.of("monthly", "mensuelle") : "");
    }

    /** "2011, 2016-2018": years in order, with runs as spans. */
    private static String spans(List<Integer> years) {
        List<String> out = new ArrayList<>();
        for (int i = 0; i < years.size(); i++) {
            int start = i;
            while (i + 1 < years.size() && years.get(i + 1) == years.get(i) + 1) {
                i++;
            }
            out.add(years.get(start) + (i == start ? "" : "-" + years.get(i)));
        }
        return String.join(", ", out);
    }

    private static int lastYear(Map<String, Object> survey) {
        return Json.array(survey.get("releases")).stream()
                .mapToInt(release -> ((Long) Json.object(release).get("year")).intValue()).max().orElse(0);
    }

    private static void releases(Map<String, Object> survey) {
        SFIToolkit.displayln("");
        SFIToolkit.displayln("{txt}" + StataMain.plain(Pumf.title(survey)));
        for (String file : Pumf.files(survey).keySet()) {
            List<Map<String, Object>> releases = Pumf.releases(survey, file);
            String option = file.equals(Pumf.files(survey).keySet().iterator().next()) ? "" : " file(" + file + ")";
            SFIToolkit.displayln("");
            SFIToolkit.displayln("  {txt}" + Text.of("file: ", "fichier : ") + "{res}" + file
                    + (option.isEmpty() ? " {txt}" + Text.of("(loads when file() is not typed)", "(chargé si file() n'est pas tapé)") : ""));
            List<String> years = new ArrayList<>();
            for (Map<String, Object> release : releases) {
                String topic = Json.text(release.get(Text.of("topic_en", "topic_fr")));
                years.add("{stata maplestats pumf " + survey.get("name") + ", year(" + release.get("year") + ")" + option
                        + StataMain.asked("") + " clear:" + release.get("year") + "}"
                        + (topic.isEmpty() ? "" : " {txt}" + StataMain.plain(topic)));
            }
            StataMain.paragraph(6, String.join(years.stream().anyMatch(year -> year.contains("{txt}")) ? "{txt}, " : " ", years));
        }
        if (survey.containsKey("monthly")) {
            SFIToolkit.displayln("");
            StataMain.paragraph(2, Text.of("Every month has its own file; later months load as they come out. One month, or several:",
                    "Chaque mois a son fichier ; les mois suivants se chargent dès leur parution. Un mois, ou plusieurs :"));
            StataMain.command("maplestats pumf " + survey.get("name") + ", year(" + lastYear(survey) + ") month(6) clear"
                    + StataMain.asked(""), false);
            StataMain.command("maplestats pumf " + survey.get("name") + ", year(" + (lastYear(survey) - 1) + "/" + lastYear(survey)
                    + ") month(3 9) clear" + StataMain.asked(""), false);
        }
    }

    /** What is known before a download: the catalogue, and the variables as the server reads them from the zip's codebook. */
    private static void describe(Map<String, Object> survey) {
        releases(survey);
        SFIToolkit.displayln("");
        for (String file : Pumf.files(survey).keySet()) {
            List<Map<String, Object>> releases = Pumf.releases(survey, file);
            Map<String, Object> last = releases.get(releases.size() - 1);
            StataMain.paragraph(2, "{txt}" + file + Text.of(": weight {res}", " : poids {res}")
                    + Json.text(last.get("weight")).replace(" ", Text.of(" or ", " ou "))
                    + "{txt}" + Text.of(", identifiers {res}", ", identifiants {res}") + Json.text(last.get("ids"))
                    + (releases.stream().anyMatch(release -> release.containsKey("replicates") || release.containsKey("replicate_data"))
                            ? "{txt}" + Text.of(", replicate weights with the option {cmd:repweights}",
                                    ", poids de répliques avec l'option {cmd:repweights}") : ""));
        }
        StataMain.paragraph(2, Text.of("Licence: Statistics Canada Open Licence", "Licence : Licence ouverte de Statistique Canada"));
        List<Map<String, Object>> releases = Pumf.releases(survey, Pumf.files(survey).keySet().iterator().next());
        Map<String, Object> last = releases.get(releases.size() - 1);
        StataMain.paragraph(2, "{browse \"" + page(last) + "\"}");
        if (Json.text(last.get("url")).contains("borealis")) {
            StataMain.paragraph(2, Text.of("Its variables show once it is loaded: type describe.",
                    "Ses variables s'affichent une fois le fichier chargé : tapez describe."));
            return;
        }
        Map<String, Object> codebook;
        try {
            codebook = Json.object(StataMain.client().run("statcan_pumf_get_codebook", Client.map(
                    "url", last.get("url"), "limit", 5000L, "lang", Text.french ? "fr" : "en")));
        } catch (MapleStatsException error) {
            StataMain.paragraph(2, Text.of("The list of variables could not be read: ", "La liste des variables n'a pas pu être lue : ")
                    + StataMain.plain(error.getMessage()));
            return;
        }
        SFIToolkit.displayln("");
        SFIToolkit.displayln("  {txt}" + Text.of("Variables of ", "Variables de ") + last.get("year"));
        Pattern replicates = Pattern.compile("(w[a-z]*bs|wepi|wt|wrpm|wrpp|bsw)_?\\d+", Pattern.CASE_INSENSITIVE);
        for (Object item : Json.array(codebook.get("variables"))) {
            Map<String, Object> variable = Json.object(item);
            String name = Json.text(variable.get("name")).trim().toLowerCase(java.util.Locale.ROOT);
            if (!replicates.matcher(name).matches()) {
                SFIToolkit.displayln("      {res}" + name + "{col 21}{txt}" + StataMain.plain(variable.get("label")));
            }
        }
    }

    private static String page(Map<String, Object> release) {
        return release.containsKey("doi") ? "https://doi.org/" + release.get("doi")
                : Json.text(release.get("page")).replace("/en/", Text.of("/en/", "/fr/"));
    }

    // What to load --------------------------------------------------------------

    // Between the calls of one command: its files, and what each of them had.
    private static List<Pumf.Part> parts = List.of();
    private static final Map<String, TreeMap<Integer, String>> LABELS = new LinkedHashMap<>();
    private static final Map<String, Set<String>> VARIABLES = new LinkedHashMap<>();
    private static final Map<String, String> DIFFERENT = new LinkedHashMap<>();
    private static final Map<String, Set<Double>> NO_ANSWER = new LinkedHashMap<>();
    private static String weight = "";

    /** The files that the periods typed stand for, latest first. */
    public static int plan(String[] args) {
        return StataMain.guarded(() -> {
            LABELS.clear();
            VARIABLES.clear();
            DIFFERENT.clear();
            NO_ANSWER.clear();
            weight = "";
            Map<String, Object> survey = Pumf.survey(local("survey"));
            Map<String, Object> files = Pumf.files(survey);
            String file = local("file").trim().toLowerCase(java.util.Locale.ROOT);
            if (file.isEmpty()) {
                file = files.keySet().iterator().next();
            } else if (!files.containsKey(file)) {
                throw syntax("option file(): " + survey.get("name") + " has " + String.join(", ", files.keySet()),
                        "option file() : " + survey.get("name") + " a " + String.join(", ", files.keySet()));
            }
            List<Map<String, Object>> releases = Pumf.releases(survey, file);
            Periods typed = new Periods(local("ms_keep"));
            boolean dated = !local("from").isEmpty() || !typed.typed.isEmpty();
            int latest = local("latest").isEmpty() ? 1 : Integer.parseInt(local("latest"));
            boolean monthly = survey.containsKey("monthly");
            if (!monthly) {
                typed.check("annual");
            }
            List<Pumf.Part> out = new ArrayList<>();
            if (!local("using").isEmpty()) {
                using(releases, typed, dated, out);
            } else if (monthly) {
                months(releases, typed, dated, latest, out);
            } else {
                for (Map<String, Object> release : releases) {
                    int year = ((Long) release.get("year")).intValue();
                    if (!dated || inside(typed, year, 0)) {
                        out.add(new Pumf.Part(release, year, 0, Json.text(release.get("url"))));
                    }
                }
                if (!dated) {
                    out.subList(0, Math.max(0, out.size() - latest)).clear();
                }
                notThere(survey, releases, typed, out);
            }
            if (out.isEmpty()) {
                throw new MapleStatsException(2000, Text.of(
                        survey.get("name") + " (" + file + ") has no release in these periods; it has ",
                        survey.get("name") + " (" + file + ") n'a pas de version dans ces périodes ; il y a ")
                        + spans(releases.stream().map(release -> ((Long) release.get("year")).intValue()).collect(Collectors.toList())));
            }
            java.util.Collections.reverse(out);
            parts = out;
            if (!dated && local("using").isEmpty() && latest == 1) {
                Pumf.Part last = out.get(0);
                StataMain.paragraph(0, Text.of("(latest release: " + last.period() + "; to load this one again whatever comes out later:)",
                        "(version la plus récente : " + last.period() + " ; pour charger celle-ci même après d'autres parutions :)"));
                StataMain.command(pinned(), false);
            }
            StataMain.result("ms_parts", String.valueOf(out.size()));
        });
    }

    /** Whether a year, or a month of it, is in the periods typed. */
    private static boolean inside(Periods typed, int year, int month) {
        String first = String.format("%d-%02d-01", year, Math.max(month, 1));
        String last = String.format("%d-%02d-31", year, month == 0 ? 12 : month);
        return (local("from").isEmpty() || last.compareTo(local("from")) >= 0)
                && (local("to").isEmpty() || first.compareTo(local("to")) <= 0)
                && typed.keeps(month == 0 ? String.valueOf(year) : first.substring(0, 7));
    }

    /** The years typed one by one that a survey did not have. */
    private static void notThere(Map<String, Object> survey, List<Map<String, Object>> releases, Periods typed, List<Pumf.Part> out) {
        if (local("from").isEmpty() || out.isEmpty()) {
            return;
        }
        Set<Integer> there = out.stream().map(part -> part.year).collect(Collectors.toSet());
        int first = Math.max(Integer.parseInt(local("from").substring(0, 4)), ((Long) releases.get(0).get("year")).intValue());
        int last = Math.min(Integer.parseInt(local("to").substring(0, 4)), lastYear(survey));
        List<Integer> missing = new ArrayList<>();
        for (int year = first; year <= last; year++) {
            if (!there.contains(year) && inside(typed, year, 0)) {
                missing.add(year);
            }
        }
        if (!missing.isEmpty()) {
            StataMain.paragraph(0, Text.of("(no release of " + survey.get("name") + " for " + spans(missing) + ")",
                    "(pas de version de " + survey.get("name") + " pour " + spans(missing) + ")"));
        }
    }

    // The newest month found in this session.
    private static int newest = 0;

    /** A survey with a file a month: a zip a year for the years that are over, then one a month. */
    private static void months(List<Map<String, Object>> releases, Periods typed, boolean dated, int latest, List<Pumf.Part> out) {
        Map<String, Object> last = releases.get(releases.size() - 1);
        int whole = ((Long) last.get("year")).intValue();
        Map<Integer, Map<String, Object>> years = new HashMap<>();
        releases.forEach(release -> years.put(((Long) release.get("year")).intValue(), release));
        boolean later = !dated || local("to").compareTo((whole + 1) + "-01-01") >= 0;
        if (later && newest == 0) {
            LocalDate month = LocalDate.now().minusMonths(1);
            newest = whole * 12 + 12;
            for (int i = 0; i < 8 && month.getYear() > whole; i++, month = month.minusMonths(1)) {
                Pumf.Part part = new Pumf.Part(last, month.getYear(), month.getMonthValue(), "");
                if (StataMain.client().size(part.pattern("monthly").pattern()) > 0) {
                    newest = month.getYear() * 12 + month.getMonthValue();
                    break;
                }
            }
        }
        int end = later ? newest : whole * 12 + 12;
        int first = ((Long) releases.get(0).get("year")).intValue() * 12 + 1;
        for (int at = dated ? first : Math.max(first, end - latest + 1); at <= end; at++) {
            int year = (at - 1) / 12;
            int month = (at - 1) % 12 + 1;
            if (dated && !inside(typed, year, month)) {
                continue;
            }
            Map<String, Object> release = years.get(year);
            Pumf.Part template = new Pumf.Part(last, year, month, "");

            // A year over since this version of the package may have its zip by now.
            if (release == null && end >= year * 12 + 12
                    && StataMain.client().size(template.pattern("annual").pattern()) > 0) {
                release = new LinkedHashMap<>(last);
                release.put("year", (long) year);
                release.put("url", template.pattern("annual").pattern());
            }
            if (release != null) {
                years.put(year, release);
            }
            out.add(new Pumf.Part(release == null ? last : release, year, month,
                    release == null ? template.pattern("monthly").pattern() : Json.text(release.get("url"))));
        }
    }

    /** A zip, or a Stata file, that the user downloaded. */
    private static void using(List<Map<String, Object>> releases, Periods typed, boolean dated, List<Pumf.Part> out) throws IOException {
        Path file = StataMain.resolve(Options.unquote(local("using")));
        if (!Files.isRegularFile(file)) {
            throw new MapleStatsException(601, Text.of("file not found: ", "fichier introuvable : ") + file);
        }
        Map<String, Object> last = releases.get(releases.size() - 1);
        if (last.containsKey("monthly")) {
            try (ZipFile zip = Pumf.open(file)) {
                for (ZipEntry entry : java.util.Collections.list(zip.entries())) {
                    Matcher month = Pattern.compile("(?i)(?:.*/)?pub(\\d\\d)(\\d\\d)\\.csv").matcher(entry.getName());
                    if (month.matches()) {
                        int year = Integer.parseInt(month.group(2));
                        year += year > 75 ? 1900 : 2000;
                        if (!dated || inside(typed, year, Integer.parseInt(month.group(1)))) {
                            out.add(new Pumf.Part(last, year, Integer.parseInt(month.group(1)), ""));
                        }
                    }
                }
            }
            out.sort(java.util.Comparator.comparing(Pumf.Part::period));
        } else {
            List<Map<String, Object>> found = releases.stream().filter(release -> dated
                    ? inside(typed, ((Long) release.get("year")).intValue(), 0)
                    : file.getFileName().toString().equalsIgnoreCase(Json.text(release.get("url")).replaceAll(".*/", ""))
                            || file.getFileName().toString().equalsIgnoreCase(
                                    new Pumf.Part(release, ((Long) release.get("year")).intValue(), 0, Json.text(release.get("url"))).cached()))
                    .collect(Collectors.toList());
            if (found.size() != 1) {
                throw syntax("using: add the year of the file, such as year(" + last.get("year") + ")",
                        "using : ajoutez l'année du fichier, comme year(" + last.get("year") + ")");
            }
            out.add(new Pumf.Part(found.get(0), ((Long) found.get(0).get("year")).intValue(), 0, ""));
        }
        out.forEach(part -> part.file = file);
    }

    /** The command that loads these same files. */
    private static String pinned() {
        Pumf.Part last = parts.get(0);
        String file = local("file").isEmpty() ? "" : " file(" + local("file").trim() + ")";
        String years = parts.stream().map(part -> part.year).distinct().sorted().map(String::valueOf).collect(Collectors.joining(" "));
        String months = parts.stream().filter(part -> part.month > 0).map(part -> part.month).distinct().sorted()
                .map(String::valueOf).collect(Collectors.joining(" "));
        String periods = "year(" + years + ")" + (months.isEmpty() ? "" : " month(" + months + ")");

        // The last months of one year and the first of the next are not some months of both.
        if (!months.isEmpty() && years.split(" ").length * months.split(" ").length != parts.size()) {
            Pumf.Part first = parts.get(parts.size() - 1);
            periods = "from(" + first.year + "m" + first.month + ") to(" + last.year + "m" + last.month + ")";
        }
        return "maplestats pumf " + last.text("name") + local("ms_if") + ", " + periods + file
                + (local("keep").isEmpty() ? "" : " keep(" + local("keep").trim() + ")")
                + (local("repweights").isEmpty() ? "" : " repweights") + (local("svyset").isEmpty() ? "" : " svyset")
                + (local("label").isEmpty() ? "" : " nolabel") + StataMain.asked("") + " clear";
    }

    // One file ------------------------------------------------------------------

    private static void fetch(Pumf.Part part) throws IOException {
        if (part.file != null) {
            return;
        }
        String folder = local("ms_cache").isEmpty() ? StataMain.setting("MAPLESTATS_CACHE", local("ms_default")) : local("ms_cache");
        Path file = StataMain.resolve(folder).resolve(part.cached());
        boolean again = !local("ms_cache_replace").isEmpty()
                && parts.stream().noneMatch(other -> file.equals(other.file));
        if (!Files.isRegularFile(file) || again) {
            long size = StataMain.client().size(part.url);
            StataMain.paragraph(0, Text.of("(downloading ", "(téléchargement de ") + part.url
                    + (size < 0 ? "" : ", " + StataMain.megabytes(size)) + " ...)");
            StataMain.client().download(part.url, file, "maplestats pumf " + part.text("name") + Text.of(" using <the file>", " using <le fichier>")
                    + ", year(" + part.year + ")" + (part.month == 0 ? "" : " month(" + part.month + ")") + " clear");
        }
        part.file = file;
    }

    /** Loads a text file, or gives the path of a Stata file, which the .ado opens itself. */
    public static int load(String[] args) {
        return StataMain.guarded(() -> {
            Pumf.Part part = parts.get(Integer.parseInt(local("ms_i")) - 1);
            fetch(part);
            StataMain.result("ms_dta", "");
            if (part.text("format").equals("dta")) {
                StataMain.result("ms_dta", part.file.toString());
                return;
            }
            try (ZipFile zip = Pumf.open(part.file)) {
                ZipEntry data = Pumf.data(zip, part);
                if (part.text("format").equals("zipped dta")) {
                    try (InputStream in = zip.getInputStream(data)) {
                        Files.copy(in, Path.of(local("ms_temp")), java.nio.file.StandardCopyOption.REPLACE_EXISTING);
                    }
                    StataMain.result("ms_dta", local("ms_temp"));
                    return;
                }
                text(zip, data, part);
            }
        });
    }

    /** The variables to load: all but the replicate weights, or those of keep(), and always those that estimates need. */
    private static boolean wanted(Pumf.Part part, String name) {
        List<String> always = Options.words(part.text("weight") + " " + part.text("ids") + " " + part.text("dates"));
        if (always.contains(name)) {
            return true;
        }
        String replicates = part.text("replicates");
        if (!replicates.isEmpty() && name.matches(replicates)) {
            return !local("repweights").isEmpty();
        }
        List<String> keep = Options.words(local("keep"));
        return keep.isEmpty() || Pumf.wanted(keep).matcher(name).matches() || Options.words(local("ms_ifwords")).contains(name);
    }

    private static void text(ZipFile zip, ZipEntry data, Pumf.Part part) throws IOException {
        Pumf.Cards cards = Pumf.cards(zip, part, data);

        // A CSV names its own columns; a text file has them in its dictionary.
        List<Pumf.Column> columns = new ArrayList<>(cards.columns);
        Map<String, Object> decimals = Json.object(part.release.get("decimals"));
        List<Pumf.Column> kept = new ArrayList<>();
        long[] total = {0};
        Pumf.read(zip, data, columns, (row, number) -> {
            StataMain.stopped(number);
            if (number == 1) {
                columns.stream().filter(column -> wanted(part, column.name)).forEach(kept::add);
            }
            total[0] = number;
            for (Pumf.Column column : kept) {
                column.see(row.get(column));
            }
        });
        StataMain.failOn(Data.setObsTotal(total[0]), Text.of("not enough memory for " + total[0] + " observations",
                "mémoire insuffisante pour " + total[0] + " observations"));
        for (Pumf.Column column : kept) {
            column.decimals = decimals.containsKey(column.name) ? ((Long) decimals.get(column.name)).intValue() : 0;
            add(column);
            String label = cards.labels.get(column.name);
            if (label != null) {
                Data.setVarLabel(column.index, StataMain.inert(Shape.label(label, "")));
            }
        }
        Pumf.read(zip, data, columns, (row, number) -> {
            StataMain.stopped(number);
            for (Pumf.Column column : kept) {
                store(column, number, row.get(column));
            }
        });
        if (!local("repweights").isEmpty() && !part.text("replicate_data").isEmpty()) {
            replicates(zip, part, data, columns);
        }
        if (local("label").isEmpty()) {
            kept.stream().filter(column -> !column.text).forEach(column -> label(column, cards));
        }
        dated(part);
        Data.updateModified();
    }

    private static void add(Pumf.Column column) {
        if (Data.getVarIndex(column.name) > 0) {
            throw new MapleStatsException(MapleStatsException.TOOL, Text.of("two columns are named ", "deux colonnes se nomment ") + column.name);
        }
        boolean whole = !column.fraction && column.decimals == 0;
        int rc = column.text ? column.width > 2045 ? Data.addVarStrL(column.name) : Data.addVarStr(column.name, column.width)
                : whole && column.low >= -127 && column.high <= 100 ? Data.addVarByte(column.name)
                : whole && column.low >= -32767 && column.high <= 32740 ? Data.addVarInt(column.name)
                : whole && column.low >= -2147483647 && column.high <= 2147483620 ? Data.addVarLong(column.name)
                : Data.addVarDouble(column.name);
        StataMain.failOn(rc, Text.of("could not add the variable " + column.name + "; with many variables, set maxvar or keep()",
                "impossible d'ajouter la variable " + column.name + " ; avec beaucoup de variables, set maxvar ou keep()"));
        column.index = Data.getVarIndex(column.name);
        if (!column.text && column.high > 9_999_999) {
            Data.setVarFormat(column.index, "%12.0g");
        }
    }

    private static void store(Pumf.Column column, long at, String value) {
        int rc = column.text ? Data.storeStr(column.index, at, StataMain.inert(value))
                : value.isEmpty() || value.equals(".") ? 0
                : Data.storeNum(column.index, at, Pumf.number(value) / Math.pow(10, column.decimals));
        StataMain.failOn(rc, Text.of("could not fill the variable ", "impossible de remplir la variable ") + column.name);
    }

    /** The replicate weights of a file of their own, put on the record with the same identifier. */
    private static void replicates(ZipFile zip, Pumf.Part part, ZipEntry data, List<Pumf.Column> columns) throws IOException {
        ZipEntry entry = Pumf.find(zip, part.pattern("replicate_data"));
        if (entry == null) {
            throw new MapleStatsException(MapleStatsException.TOOL, Text.of(
                    "the zip has no file of replicate weights", "le zip n'a pas de fichier de poids de répliques"));
        }
        String id = part.text("ids");
        Pumf.Column own = columns.stream().filter(column -> column.name.equals(id)).findFirst().orElseThrow();
        Map<String, Long> rows = new HashMap<>();
        Pumf.read(zip, data, new ArrayList<>(columns), (row, number) -> rows.put(row.get(own).replaceAll("^0+(?=.)", ""), number));
        Pumf.Cards cards = new Pumf.Cards();
        Map<String, Object> plain = new LinkedHashMap<>(part.release);
        plain.keySet().removeAll(List.of("stem", "labels_en", "labels_fr"));
        cards.columns.addAll(Pumf.cards(zip, new Pumf.Part(plain, part.year, 0, ""), entry).columns);
        Pumf.Column key = cards.columns.stream().filter(column -> column.name.equals(id)).findFirst().orElseThrow();
        List<Pumf.Column> weights = cards.columns.stream().filter(column -> column.name.matches("[a-z_]+\\d+")
                && Data.getVarIndex(column.name) <= 0).collect(Collectors.toList());
        for (Pumf.Column column : weights) {
            column.fraction = true;
            add(column);
        }
        long[] found = {0};
        Pumf.read(zip, entry, cards.columns, (row, number) -> {
            StataMain.stopped(number * 100);
            Long at = rows.get(row.get(key).replaceAll("^0+(?=.)", ""));
            if (at != null) {
                found[0]++;
                for (Pumf.Column column : weights) {
                    store(column, at, row.get(column));
                }
            }
        });
        if (found[0] < rows.size()) {
            StataMain.paragraph(0, Text.of("(" + (rows.size() - found[0]) + " records have no replicate weights)",
                    "(" + (rows.size() - found[0]) + " enregistrements n'ont pas de poids de répliques)"));
        }
        StataMain.result("ms_replicates", weights.stream().map(column -> column.name).collect(Collectors.joining(" ")));
    }

    private static void label(Pumf.Column column, Pumf.Cards cards) {
        Map<Double, String> codes = cards.codes.getOrDefault(cards.sets.getOrDefault(column.name, ""), Map.of());
        Set<Double> noAnswer = Pumf.noAnswer(codes);
        noAnswer.removeIf(code -> code < column.low || code > column.high);
        if (!noAnswer.isEmpty()) {
            NO_ANSWER.computeIfAbsent(column.name, key -> new LinkedHashSet<>()).addAll(noAnswer);
        }
        boolean named = false;
        for (Map.Entry<Double, String> code : codes.entrySet()) {
            double value = code.getKey() / Math.pow(10, column.decimals);

            // Stata labels whole numbers up to this one.
            if (value == Math.rint(value) && Math.abs(value) <= 2147483620) {
                if (!named) {
                    ValueLabel.createLabel(column.name);
                    named = true;
                }
                ValueLabel.setLabelValue(column.name, (int) value, StataMain.inert(code.getValue()));
            }
        }
        if (named) {
            ValueLabel.setVarValueLabel(column.index, column.name);
        }
    }

    /** The survey's date, which every record of a file shares: a month, or a year. */
    private static void dated(Pumf.Part part) {
        String name = Data.getVarIndex("date") > 0 ? "release" : "date";
        StataMain.failOn(Data.addVarInt(name), Text.of("could not add the variable ", "impossible d'ajouter la variable ") + name);
        int index = Data.getVarIndex(name);
        Data.setVarFormat(index, part.month == 0 ? "%ty" : "%tm");
        Data.setVarLabel(index, Text.of("Survey date", "Date de l'enquête"));
        int value = part.month == 0 ? part.year : (part.year - 1960) * 12 + part.month - 1;
        for (long i = 1; i <= Data.getObsTotal(); i++) {
            Data.storeNum(index, i, value);
        }
        StataMain.result("ms_date", name);
    }

    /** After each file is in memory: what a Stata file needs, and what its labels say against the other releases'. */
    public static int loaded(String[] args) {
        return StataMain.guarded(() -> {
            Pumf.Part part = parts.get(Integer.parseInt(local("ms_i")) - 1);
            if (!local("ms_dta").isEmpty()) {
                dated(part);
                Data.updateModified();
            }
            Set<String> names = new LinkedHashSet<>();
            List<String> drop = new ArrayList<>();
            List<String> replicates = new ArrayList<>(Options.words(local("ms_replicates")));
            String pattern = part.text("replicates");
            for (int i = 1; i <= Data.getVarCount(); i++) {
                String name = Data.getVarName(i);
                boolean replicate = !pattern.isEmpty() && name.matches(pattern);
                if (!name.equals(local("ms_date")) && !replicates.contains(name) && !wanted(part, name)) {
                    drop.add(name);
                    continue;
                }
                names.add(name);
                if (replicate && !replicates.contains(name)) {
                    replicates.add(name);
                }
                if (Options.words(part.text("weight")).contains(name)) {
                    if (weight.isEmpty()) {
                        weight = name;
                    } else if (!weight.equals(name)) {
                        drop.add(name);
                        StataMain.result("ms_reweight", name);
                    }
                }
                String label = Json.text(ValueLabel.getVarValueLabel(i));
                if (!label.isEmpty()) {
                    TreeMap<Integer, String> codes = LABELS.computeIfAbsent(name, key -> new TreeMap<>());
                    for (Map.Entry<LabelValue, String> item
                            : ValueLabel.getValueLabels(label, new HashMap<LabelValue, String>()).entrySet()) {
                        Integer code = item.getKey().getValue();
                        String text = item.getValue();
                        if (code == null) {
                            continue;
                        }
                        String before = codes.putIfAbsent(code, text);
                        if (before != null && !same(before, text)) {
                            DIFFERENT.putIfAbsent(name, code + " = " + before + " / " + text + " (" + part.period() + ")");
                        }
                    }
                }
            }
            drop.remove(local("ms_reweight"));
            VARIABLES.put(part.period(), names);
            StataMain.result("ms_drop", String.join(" ", drop));
            StataMain.result("ms_replicates", String.join(" ", replicates));
            StataMain.result("ms_weight", weight);
            if (weight.isEmpty()) {
                throw new MapleStatsException(MapleStatsException.TOOL, Text.of(
                        "the file has no weight " + part.text("weight") + ", so no estimate could be made from it",
                        "le fichier n'a pas de poids " + part.text("weight") + " : aucune estimation ne serait possible"));
            }
            if (Integer.parseInt(local("ms_i")) < parts.size()) {
                return;
            }
            for (String word : Options.words(local("keep"))) {
                Pattern typed = Pumf.wanted(List.of(word));
                if (VARIABLES.values().stream().flatMap(Set::stream).noneMatch(name -> typed.matcher(name).matches())) {
                    throw new MapleStatsException(111, Text.of(
                            "option keep(): " + part.text("name") + " has no variable " + word + " in " + part.period(),
                            "option keep() : " + part.text("name") + " n'a pas de variable " + word + " en " + part.period()));
                }
            }
        });
    }

    private static boolean same(String one, String other) {
        return one.toLowerCase(java.util.Locale.ROOT).replaceAll("[^\\p{L}0-9]", "")
                .equals(other.toLowerCase(java.util.Locale.ROOT).replaceAll("[^\\p{L}0-9]", ""));
    }

    // The whole dataset ---------------------------------------------------------

    /** Labels of every release, the source in the notes, and what to know before an estimate. */
    public static int finish(String[] args) {
        return StataMain.guarded(() -> {
            if (parts.size() > 1) {
                LABELS.forEach((name, codes) -> {
                    int index = Data.getVarIndex(name);
                    if (index > 0 && !Data.isVarTypeStr(index)) {
                        codes.forEach((code, text) -> ValueLabel.setLabelValue(ValueLabel.getVarValueLabel(index), code, StataMain.inert(text)));
                    }
                });
            }
            Pumf.Part last = parts.get(0);
            String periods = last.month > 0
                    ? parts.stream().map(Pumf.Part::period).sorted().collect(Collectors.joining(", "))
                    : spans(parts.stream().map(part -> part.year).sorted().collect(Collectors.toList()));
            if (last.month > 0 && parts.size() > 3) {
                periods = parts.get(parts.size() - 1).period() + Text.of(" to ", " à ") + last.period()
                        + " (" + parts.size() + Text.of(" months)", " mois)");
            }

            // One source for each page: the catalogue's, or a deposit in Borealis.
            Map<String, List<Pumf.Part>> pages = new LinkedHashMap<>();
            parts.forEach(part -> pages.computeIfAbsent(page(part.release), key -> new ArrayList<>()).add(part));
            List<String> citations = new ArrayList<>();
            List<Object> sources = new ArrayList<>();
            Map<String, Object> first = null;
            Map<String, Object> arguments = new LinkedHashMap<>();
            arguments.put("command", pinned());
            for (Map.Entry<String, List<Pumf.Part>> page : pages.entrySet()) {
                List<Pumf.Part> own = page.getValue();
                String when = pages.size() == 1 ? periods
                        : spans(own.stream().map(part -> part.year).sorted().collect(Collectors.toList()));
                String citation = Text.of("Statistics Canada. ", "Statistique Canada. ") + Pumf.title(last.release)
                        + Text.of(", public use microdata file, ", ", fichier de microdonnées à grande diffusion, ") + when
                        + (own.get(0).release.containsKey("doi") ? ". Borealis" : "") + ". " + page.getKey();
                Map<String, Object> provenance = new LinkedHashMap<>();
                provenance.put("source", "statcan-pumf");
                provenance.put("url", page.getKey());
                provenance.put("queried_at", Files.getLastModifiedTime(own.get(0).file).toInstant().toString());
                provenance.put("licence", Text.of("Statistics Canada Open Licence", "Licence ouverte de Statistique Canada"));
                first = first == null ? provenance : first;
                citations.add(citation);
                sources.addAll(Cite.sources("pumf", Map.of("provenance", provenance), List.of(citation)));
            }
            StataMain.document("pumf", arguments, citations, List.of(), List.of(), List.of(), List.of(), List.of(), first);
            StataMain.keepSources(sources);
            Characteristic.setDtaChar("maplestats_shape", "long");

            long total = Data.getObsTotal();
            StataMain.paragraph(0, "(" + StataMain.counted(total, "observation") + Text.of(" of ", " : ") + StataMain.plain(Pumf.title(last.release))
                    + ", " + periods + ")");
            remark(Text.of("Estimates of the population need the weight, such as [pw=" + weight + "]; counts of records do not describe it.",
                    "Les estimations de la population exigent le poids, comme [pw=" + weight + "] ; le nombre d'enregistrements ne la décrit pas."));
            if (parts.size() > 1) {
                remark(Text.of("The weights are not rescaled: each of the " + parts.size() + " releases adds up to its whole population, so for an"
                        + " average of them divide totals by " + parts.size() + ".",
                        "Les poids ne sont pas rajustés : chacune des " + parts.size() + " versions totalise sa population entière ; pour leur"
                        + " moyenne, divisez les totaux par " + parts.size() + "."));
            }
            if (!DIFFERENT.isEmpty()) {
                remark(Text.of("The same code has another label in another release, and the labels shown are the latest's. Check before you"
                        + " compare: ", "Un même code a une autre étiquette dans une autre version, et les étiquettes affichées sont les plus"
                        + " récentes. Vérifiez avant de comparer : ")
                        + some(DIFFERENT.entrySet().stream().map(item -> item.getKey() + " (" + item.getValue() + ")").collect(Collectors.toList()), 4));
            }
            partial();
            noAnswer();
            for (Pumf.Part part : parts) {
                String caution = part.text(Text.of("caution_en", "caution_fr"));
                if (!caution.isEmpty()) {
                    remark(part.period() + ": " + caution);
                }
                if (part.release.containsKey("unlabelled") || part.text("labels_en").equals("none")) {
                    remark(Text.of("The " + part.period() + " file has no labels that Stata can read; its codebook is a document in " + part.file,
                            "Le fichier de " + part.period() + " n'a pas d'étiquettes lisibles par Stata ; son dictionnaire est un document dans " + part.file));
                }
            }
            StataMain.result("ms_citation", String.join(" ", citations));
            StataMain.result("ms_command", pinned());
            StataMain.result("ms_file", last.file.toString());
            StataMain.result("ms_variance", last.text("variance").replace("{replicates}", local("ms_replicates")));
            StataMain.result("ms_guide", last.text("guide"));
        });
    }

    private static String some(List<String> items, int most) {
        return String.join("; ", items.subList(0, Math.min(most, items.size())))
                + (items.size() > most ? Text.of("; and " + (items.size() - most) + " more", " ; et " + (items.size() - most) + " de plus") : "");
    }

    /** Said now, and kept in the notes. */
    private static void remark(String text) {
        StataMain.paragraph(0, StataMain.plain(text));
        StataMain.addNote(text);
    }

    private static void partial() {
        if (VARIABLES.size() < 2) {
            return;
        }
        Set<String> every = new LinkedHashSet<>();
        VARIABLES.values().forEach(every::addAll);
        List<String> absent = every.stream().filter(name -> Data.getVarIndex(name) > 0
                && !VARIABLES.values().stream().allMatch(names -> names.contains(name))).collect(Collectors.toList());
        if (!absent.isEmpty()) {
            remark(Text.of("Not in every release, and missing where they are not: ", "Absentes de certaines versions, où elles sont manquantes : ")
                    + some(absent, 12));
        }
    }

    private static void noAnswer() {
        List<String> there = NO_ANSWER.keySet().stream().filter(name -> Data.getVarIndex(name) > 0).collect(Collectors.toList());
        if (there.isEmpty()) {
            return;
        }
        String name = there.get(0);
        remark(Text.of("Amounts with codes for no answer (valid skip, not stated), which are numbers until you recode them: ",
                "Montants avec des codes pour l'absence de réponse (enchaînement valide, non déclaré), qui restent des nombres tant que vous ne"
                        + " les recodez pas : ") + some(there, 8));
        StataMain.command("mvdecode " + name + ", mv(" + NO_ANSWER.get(name).stream().map(code -> String.format("%.0f", code))
                .collect(Collectors.joining(" ")) + ")", false);
    }
}
