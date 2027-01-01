import io.danielstats.maplestats.Basis;
import io.danielstats.maplestats.Cache;
import io.danielstats.maplestats.Cite;
import io.danielstats.maplestats.Client;
import io.danielstats.maplestats.Computed;
import io.danielstats.maplestats.Frame;
import io.danielstats.maplestats.Json;
import io.danielstats.maplestats.MapleStatsException;
import io.danielstats.maplestats.Options;
import io.danielstats.maplestats.Shape;
import io.danielstats.maplestats.Table;
import io.danielstats.maplestats.Text;
import io.danielstats.maplestats.Tidy;
import java.net.Authenticator;
import java.net.PasswordAuthentication;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Runs the client's Java classes for test_client.py: reads one JSON list of requests from
 * standard input and writes the list of answers, so one JVM serves every test.
 */
public final class Driver {
    private static final Map<String, Client> CLIENTS = new LinkedHashMap<>();

    public static void main(String[] args) throws Exception {
        List<Object> answers = new ArrayList<>();
        for (Object request : Json.array(Json.parse(new String(System.in.readAllBytes(), StandardCharsets.UTF_8)))) {
            Map<String, Object> answer = new LinkedHashMap<>();
            try {
                answer.put("value", answer(Json.object(request)));
            } catch (MapleStatsException error) {
                answer.put("rc", (long) error.rc);
                answer.put("error", error.getMessage());
            } catch (IllegalArgumentException error) {
                answer.put("error", error.getMessage());
            }
            answers.add(answer);
        }
        System.out.write(Json.write(answers).getBytes(StandardCharsets.UTF_8));
        System.out.flush();
    }

    /** The settings Stata's loadStataProxySettings makes for a proxy; without a password, the user is "". */
    private static void useProxy(String port, String user) {
        System.setProperty("http.proxyHost", "127.0.0.1");
        System.setProperty("http.proxyPort", port);
        Authenticator.setDefault(new Authenticator() {
            @Override
            protected PasswordAuthentication getPasswordAuthentication() {
                return new PasswordAuthentication(user, "pass".toCharArray());
            }
        });
    }

    private static Object answer(Map<String, Object> request) throws Exception {
        String text = Json.text(request.get("text"));
        switch (Json.text(request.get("do"))) {
            case "json":
                return Json.parse(text);
            case "tidy":
                Object payload = Tidy.resolveSharedNotes(request.get("payload"));
                Tidy.Rows result = Tidy.rows(payload);
                Map<String, Object> tidy = new LinkedHashMap<>();
                tidy.put("rows", result.rows);
                tidy.put("left_out", result.leftOut);
                tidy.put("provenance", Tidy.provenance(payload));
                tidy.put("citations", Tidy.citations(payload));
                tidy.put("matched", Tidy.matched(payload));
                tidy.put("unread", Tidy.unread(payload));
                tidy.put("nothing", Tidy.nothing(payload));
                return tidy;
            case "nothing":
                throw Tidy.nothingFound("a_tool", request.get("payload"));
            case "basis":
                return Basis.problem(Json.text(request.get("unit")), text, Json.text(request.get("title")));
            case "series_label":
                return Shape.seriesLabel(text);
            case "names":
                List<String> names = new ArrayList<>();
                Json.array(request.get("names")).forEach(name -> names.add(Json.text(name)));
                return Tidy.cleanNames(names);
            case "frame":
                List<Map<String, Object>> rows = new ArrayList<>();
                Json.array(request.get("rows")).forEach(row -> rows.add(Json.object(row)));
                Map<String, Object> frame = new LinkedHashMap<>();
                for (Frame.Column column : new Frame(rows).columns) {
                    frame.put(column.name, column.values);
                }
                return frame;
            case "shape":
                Object whole = Tidy.resolveSharedNotes(request.get("payload"));
                List<String> computed = new Computed(whole).notes;
                Shape shape = new Shape(whole, Tidy.rows(whole).rows,
                        Boolean.TRUE.equals(request.get("all")), Boolean.TRUE.equals(request.get("wide")));
                Frame shaped = new Frame(shape.rows);
                shaped.convertDates(shape.frequency);
                Map<String, Object> columns = new LinkedHashMap<>();
                for (Frame.Column column : shaped.columns) {
                    List<Object> about = new ArrayList<>();
                    about.add(column.format);
                    about.add(shape.labels.get(column.source));
                    about.add(column.values);
                    columns.put(column.name, about);
                }
                Map<String, Object> outcome = new LinkedHashMap<>();
                outcome.put("columns", columns);
                outcome.put("computed", computed);
                outcome.put("flags", shape.flags);
                outcome.put("dropped", shape.dropped);
                outcome.put("basis", shape.basis);
                outcome.put("time", shaped.time());
                outcome.put("panel", shaped.panel());
                return outcome;
            case "cite":
                Object cited = request.get("payload");
                List<Object> sources = Cite.grouped(Cite.sources("a_tool", cited, Cite.named(cited, Tidy.citations(cited))));
                return Boolean.TRUE.equals(request.get("bibtex")) ? Cite.bibtex(sources) : Cite.text(sources);
            case "table":
                Table table = new Table(Json.object(request.get("metadata")));
                List<Object> options = new ArrayList<>();
                table.dimensions.forEach(dimension -> options.add(dimension.option));
                if (text.isEmpty()) {
                    return options;
                }
                Map<Table.Dimension, String> typed = new LinkedHashMap<>();
                Options.parse(text).forEach((name, value) -> typed.put(table.dimension(name), Json.text(value)));
                List<List<Table.Member>> chosen = new ArrayList<>();
                List<Integer> named = new ArrayList<>();
                for (Table.Dimension dimension : table.dimensions) {
                    if (typed.containsKey(dimension)) {
                        named.add(chosen.size());
                        chosen.add(table.pick(dimension, typed.get(dimension)));
                    } else {
                        chosen.add(List.of(table.usual(dimension)));
                    }
                }
                List<List<Table.Member>> series = Table.combinations(chosen, 4);
                List<Object> pairs = new ArrayList<>();
                List<String> variables = Table.names(series, Table.varying(chosen), named);
                for (int i = 0; i < series.size(); i++) {
                    pairs.add(variables.get(i) + "=" + Table.coordinate(series.get(i)));
                }
                return pairs;
            case "cache":
                Cache cache = new Cache(Path.of(Json.text(request.get("folder"))),
                        Json.text(request.getOrDefault("server", "https://a")), "a_tool", Options.parse(text));
                if (request.containsKey("payload")) {
                    cache.write(new LinkedHashMap<>(), Json.write(request.get("payload")));
                }
                Map<String, Object> saved = cache.read();
                return saved == null ? null : saved.get("payload");
            case "french":
                Text.french = true;
                try {
                    return Options.parse(text);
                } finally {
                    Text.french = false;
                }
            case "arguments":
                return Options.arguments(Options.parse(text), Json.object(request.get("schema")));
            case "write":
                return Options.write(Json.object(request.get("arguments")));
            case "run":
                String url = Json.text(request.get("url"));
                if (request.containsKey("proxy")) {
                    useProxy(Json.text(request.get("proxy")), Json.text(request.getOrDefault("proxy_user", "user")));
                }
                boolean stop = Boolean.TRUE.equals(request.get("stop"));
                Client client = CLIENTS.computeIfAbsent(url, u -> new Client(u, "secret", () -> stop));
                String tool = Json.text(request.get("tool"));
                return client.run(tool, client.arguments(tool, text));
            default:
                throw new IllegalArgumentException("unknown request");
        }
    }
}
