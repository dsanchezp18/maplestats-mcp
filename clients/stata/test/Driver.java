import io.danielstats.maplestats.Client;
import io.danielstats.maplestats.Frame;
import io.danielstats.maplestats.Json;
import io.danielstats.maplestats.MapleStatsException;
import io.danielstats.maplestats.Options;
import io.danielstats.maplestats.Tidy;
import java.net.Authenticator;
import java.net.PasswordAuthentication;
import java.nio.charset.StandardCharsets;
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

    /** The settings Stata's loadStataProxySettings makes for a proxy with a password. */
    private static void useProxy(String port) {
        System.setProperty("http.proxyHost", "127.0.0.1");
        System.setProperty("http.proxyPort", port);
        Authenticator.setDefault(new Authenticator() {
            @Override
            protected PasswordAuthentication getPasswordAuthentication() {
                return new PasswordAuthentication("user", "pass".toCharArray());
            }
        });
    }

    private static Object answer(Map<String, Object> request) {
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
                return tidy;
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
            case "arguments":
                return Options.arguments(Options.parse(text), Json.object(request.get("schema")));
            case "write":
                return Options.write(Json.object(request.get("arguments")));
            case "run":
                String url = Json.text(request.get("url"));
                if (request.containsKey("proxy")) {
                    useProxy(Json.text(request.get("proxy")));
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
