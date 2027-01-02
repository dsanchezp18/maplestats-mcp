package io.danielstats.maplestats;

import java.io.IOException;
import java.io.InputStream;
import java.net.Authenticator;
import java.net.PasswordAuthentication;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.time.Duration;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.function.BooleanSupplier;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** One connection to a MapleStats server, over MCP's streamable HTTP transport. */
public final class Client {
    public static final String VERSION = "0.6.20";
    public static final String DEFAULT_URL = "https://mcp.maplestats.danielstats.io/mcp";
    private static final String PROTOCOL = "2025-06-18";

    // The hosted server lets a tool call run 230 s; this leaves room for the reply.
    private static final Duration TIMEOUT = Duration.ofSeconds(240);

    private static final Duration DOWNLOAD = Duration.ofHours(6);

    // Java reads this once, before the first request, and by default never sends a proxy's password
    // to reach an https address. Set here, it holds for a password that is typed later.
    static {
        System.setProperty("jdk.http.auth.tunneling.disabledSchemes", "");
    }

    public final String url;
    public final String token;
    private final BooleanSupplier stop;
    private final HttpClient http;
    private final Direct direct;
    private final Map<String, Map<String, Object>> tools = new LinkedHashMap<>();
    private String session = null;
    private long lastId = 0;

    /** `stop` is asked several times a second whether the user pressed Break. */
    public Client(String url, String token, BooleanSupplier stop) {
        this.url = url;
        this.token = token;
        this.stop = stop;
        this.http = connect(url);
        this.direct = new Direct(this);
    }

    static HttpClient connect(String url) {
        return connect(url, HttpClient.Redirect.NEVER);
    }

    private static HttpClient connect(String url, HttpClient.Redirect redirects) {
        HttpClient.Builder builder = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(30)).followRedirects(redirects);

        // On plain http, Java offers an HTTP/2 upgrade, and uvicorn with httptools then drops
        // the request's body (seen 2026-12-23: 0 of 180 bytes arrived).
        if (!url.startsWith("https:")) {
            builder.version(HttpClient.Version.HTTP_1_1);
        }

        // Where Stata puts its proxy user and password; HttpClient does not look there itself.
        if (proxyPassword()) {
            builder.authenticator(Authenticator.getDefault());
        }
        return builder.build();
    }

    /** Stata sets an empty user for a proxy without one; an authenticator would then only drop the token. */
    private static boolean proxyPassword() {
        PasswordAuthentication typed = Authenticator.getDefault() == null ? null
                : Authenticator.requestPasswordAuthentication(
                        "", null, 0, "http", "", "basic", null, Authenticator.RequestorType.PROXY);
        return typed != null && !Json.text(typed.getUserName()).isEmpty();
    }

    // Transport ---------------------------------------------------------------

    private static MapleStatsException connection(String message) {
        return new MapleStatsException(MapleStatsException.CONNECTION, message);
    }

    private static MapleStatsException unreachable(String message) {
        return new MapleStatsException(MapleStatsException.CONNECTION, message, Words.UNAVAILABLE);
    }

    static MapleStatsException proxy() {
        return connection(Text.of("The proxy asks for a user and a password: see help netio.",
                "Le mandataire (proxy) demande un nom d'utilisateur et un mot de passe : voir help netio."));
    }

    private static String checkConnection() {
        return Text.of(" Check your internet connection, and behind a proxy see help netio.",
                " Vérifiez votre connexion Internet et, derrière un mandataire (proxy), voyez help netio.");
    }

    private HttpResponse<String> post(Map<String, Object> body) {
        HttpRequest.Builder request;
        try {
            request = HttpRequest.newBuilder(URI.create(url));
        } catch (IllegalArgumentException error) {
            throw connection("Not a web address: " + url);
        }

        // The request's own timeout would end with the headers, which come before the tool finishes.
        request.header("content-type", "application/json")
                .header("accept", "application/json, text/event-stream")
                .header("user-agent", "maplestats-stata/" + VERSION)
                .POST(HttpRequest.BodyPublishers.ofString(Json.write(body)));
        if (!token.isEmpty()) {
            request.header("authorization", "Bearer " + token);
        }
        if (session != null) {
            request.header("mcp-session-id", session).header("mcp-protocol-version", PROTOCOL);
        }
        HttpResponse<String> response = null;

        // A busy server refuses the call before it starts, so asking again is safe.
        for (int wait : new int[] {2, 5, 10, 0}) {
            response = await(
                    http.sendAsync(request.build(), HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8)),
                    url, TIMEOUT);
            if (response.statusCode() != 503 || wait == 0) {
                break;
            }
            pause(wait);
        }
        if (response.statusCode() == 429) {
            String wait = response.headers().firstValue("retry-after").map(s -> s + Text.of(" seconds", " secondes")).orElse(Text.of("a minute", "une minute"));
            throw connection(Text.of("Too many requests to " + url + "; try again in " + wait + ".",
                    "Trop de requêtes envoyées à " + url + "; réessayez dans " + wait + "."));
        }
        return response;
    }

    void pause(double seconds) {
        for (long left = (long) (seconds * 1000); left > 0; left -= 200) {
            if (stop.getAsBoolean()) {
                throw new MapleStatsException(MapleStatsException.BREAK, "--Break--");
            }
            try {
                Thread.sleep(Math.min(200, left));
            } catch (InterruptedException error) {
                Thread.currentThread().interrupt();
                throw new MapleStatsException(MapleStatsException.BREAK, "--Break--");
            }
        }
    }

    /** The reply of `address`, which an error names; asks meanwhile whether the user pressed Break. */
    <T> HttpResponse<T> await(CompletableFuture<HttpResponse<T>> reply, String address, Duration timeout) {
        reply.orTimeout(timeout.toSeconds(), TimeUnit.SECONDS);
        while (true) {
            try {
                return reply.get(200, TimeUnit.MILLISECONDS);
            } catch (TimeoutException waiting) {
                if (stop.getAsBoolean()) {
                    reply.cancel(true);
                    throw new MapleStatsException(MapleStatsException.BREAK, "--Break--");
                }
            } catch (InterruptedException error) {
                Thread.currentThread().interrupt();
                throw new MapleStatsException(MapleStatsException.BREAK, "--Break--");
            } catch (ExecutionException error) {
                Throwable cause = error.getCause();
                if (cause instanceof TimeoutException) {
                    throw unreachable(Text.of(
                            "No answer from " + address + " within " + timeout.toSeconds() + " seconds.",
                            "Aucune réponse de " + address + " après " + timeout.toSeconds() + " secondes.") + checkConnection());
                }
                String reason = cause instanceof IOException && cause.getMessage() != null
                        ? cause.getMessage()
                        : cause.getClass().getSimpleName();
                throw unreachable(Text.of("Could not reach ", "Impossible de joindre ") + address + ": " + reason + "."
                        + checkConnection());
            }
        }
    }

    /** The size of a file in bytes, or -1 when its address does not say. */
    public long size(String address) {
        try {
            HttpRequest request = HttpRequest.newBuilder(URI.create(address)).header("user-agent", "maplestats-stata/" + VERSION)
                    .timeout(Duration.ofSeconds(10)).method("HEAD", HttpRequest.BodyPublishers.noBody()).build();
            HttpResponse<Void> response = http.send(request, HttpResponse.BodyHandlers.discarding());
            return response.statusCode() == 200 ? response.headers().firstValueAsLong("content-length").orElse(-1) : -1;
        } catch (IOException error) {
            return -1;
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
            return -1;
        }
    }

    /**
     * A file straight from its publisher, written beside `target` and then renamed, so that a
     * stopped download leaves no half file. Anything but a zip, or a Stata file, is refused:
     * Statistics Canada answers some networks with a check that only a person in a browser can pass.
     *
     * @param load the command that loads the file once a person has downloaded it
     */
    public void download(String address, Path target, String load) throws IOException {
        Files.createDirectories(target.getParent());
        Path part = Files.createTempFile(target.getParent(), target.getFileName().toString(), ".part");
        try {
            HttpRequest request = HttpRequest.newBuilder(URI.create(address))
                    .header("user-agent", "maplestats-stata/" + VERSION).GET().build();

            // Borealis sends a download on to the address where it stores the file.
            HttpClient from = address.startsWith("https://borealisdata.ca/")
                    ? connect(address, HttpClient.Redirect.NORMAL) : http;
            HttpResponse<Path> response = await(from.sendAsync(request, HttpResponse.BodyHandlers.ofFile(part,
                    StandardOpenOption.WRITE, StandardOpenOption.TRUNCATE_EXISTING)), address, DOWNLOAD);
            byte[] start;
            try (InputStream in = Files.newInputStream(part)) {
                start = in.readNBytes(11);
            }
            boolean zip = start.length > 1 && start[0] == 'P' && start[1] == 'K';
            boolean stata = target.toString().endsWith(".dta") && start.length > 10
                    && (start[0] >= 'n' && start[0] <= 's' || new String(start, StandardCharsets.US_ASCII).equals("<stata_dta>"));
            if (response.statusCode() == 200 && (zip || stata)) {
                Files.move(part, target, StandardCopyOption.REPLACE_EXISTING);
                return;
            }
            boolean challenge = response.headers().firstValue("cf-mitigated").isPresent()
                    || response.headers().firstValue("content-type").orElse("").startsWith("text/html");
            if (!challenge) {
                throw connection("HTTP " + response.statusCode() + " from " + address);
            }
            boolean borealis = from != http;
            throw new MapleStatsException(MapleStatsException.CONNECTION, Text.of(
                    (borealis ? "Borealis" : "Statistics Canada") + " answered with a check that only a person in a browser can pass (a captcha),"
                            + " and maplestats does not get around it. Download this file in your browser:\n  " + address
                            + "\nthen load it with: " + load,
                    (borealis ? "Borealis" : "Statistique Canada") + " a répondu par une vérification que seule une personne avec un navigateur peut"
                            + " passer (un captcha), et maplestats ne la contourne pas. Téléchargez ce fichier avec votre"
                            + " navigateur :\n  " + address
                            + "\npuis chargez-le avec : " + load));
        } finally {
            Files.deleteIfExists(part);
        }
    }

    private void check(HttpResponse<String> response) {
        if (response.statusCode() == 407) {
            throw proxy();
        }
        if (response.statusCode() >= 300 && response.statusCode() < 400) {
            String to = response.headers().firstValue("location").orElse("");
            throw connection(Text.of("HTTP " + response.statusCode() + ": " + url + " sends to another address, " + to
                    + ". If that is the server's, use it as MAPLESTATS_URL; if not, the network may need a sign-in in a browser.",
                    "HTTP " + response.statusCode() + " : " + url + " renvoie à une autre adresse, " + to
                    + ". Si c'est celle du serveur, mettez-la dans MAPLESTATS_URL; sinon, le réseau demande peut-être"
                    + " une connexion dans un navigateur."));
        }
        if (response.statusCode() >= 400) {
            String body = Json.text(response.body());
            throw connection("HTTP " + response.statusCode() + " from " + url + ": "
                    + body.substring(0, Math.min(300, body.length())));
        }
    }

    /** The JSON-RPC response to a request, from a JSON or server-sent-events body. */
    private Map<String, Object> message(HttpResponse<String> response) {
        List<String> messages = new ArrayList<>();
        if (response.headers().firstValue("content-type").orElse("").startsWith("application/json")) {
            messages.add(response.body());
        } else {
            StringBuilder data = new StringBuilder();
            for (String line : (Iterable<String>) (response.body() + "\n\n").lines()::iterator) {
                if (line.startsWith("data:")) {
                    data.append(data.length() == 0 ? "" : "\n").append(line.substring(5));
                } else if (line.isEmpty() && data.length() > 0) {
                    messages.add(data.toString());
                    data.setLength(0);
                }
            }
        }
        for (String text : messages) {
            Map<String, Object> message;
            try {
                message = Json.object(Json.parse(text));
            } catch (IllegalArgumentException error) {
                throw connection("The reply from " + url + " is not valid JSON.");
            }
            if (Long.valueOf(lastId).equals(message.get("id"))) {
                if (message.containsKey("error")) {
                    throw new MapleStatsException(MapleStatsException.TOOL,
                            Json.text(Json.object(message.get("error")).get("message")));
                }
                return Json.object(message.get("result"));
            }
        }
        if (response.headers().firstValue("content-type").orElse("").startsWith("text/html")) {
            throw connection(Text.of("A web page came back from " + url + " instead of data. The address may be wrong,"
                    + " or the network may need a sign-in in a browser first.",
                    url + " a renvoyé une page web au lieu de données. L'adresse est peut-être fausse, ou le réseau"
                    + " demande d'abord une connexion dans un navigateur."));
        }
        throw connection("No response to the request in the reply from " + url + ".");
    }

    static Map<String, Object> map(Object... pairs) {
        Map<String, Object> out = new LinkedHashMap<>();
        for (int i = 0; i < pairs.length; i += 2) {
            out.put((String) pairs[i], pairs[i + 1]);
        }
        return out;
    }

    private Map<String, Object> body(String method, Map<String, Object> params) {
        return map("jsonrpc", "2.0", "id", ++lastId, "method", method, "params", params);
    }

    private void open() {
        session = null;
        HttpResponse<String> response = post(body("initialize", map(
                "protocolVersion", PROTOCOL,
                "capabilities", map(),
                "clientInfo", map("name", "maplestats-stata", "version", VERSION))));
        check(response);
        message(response);
        session = response.headers().firstValue("mcp-session-id").orElse(null);
        check(post(map("jsonrpc", "2.0", "method", "notifications/initialized")));
    }

    private Object call(String tool, Map<String, Object> arguments) {
        if (session == null) {
            open();
        }
        Map<String, Object> params = map("name", tool, "arguments", arguments);
        HttpResponse<String> response = post(body("tools/call", params));
        if (response.statusCode() == 404 && session != null) {
            // The server drops idle sessions after 5 minutes: open a new one, once.
            open();
            response = post(body("tools/call", params));
        }
        check(response);
        return decode(message(response));
    }

    /** An error without the input schema the server adds for AI agents: describe shows it better. */
    private static String withoutSchema(String error) {
        String[] parts = error.split(" (Full input schema of|Schéma d'entrée complet de) ", 2);
        return parts.length == 1 ? error
                : advised(parts[0]) + Text.of("\nSee: maplestats describe ", "\nVoir : maplestats describe ") + parts[1].split("[: ]", 2)[0];
    }

    // How the server's advice to AI agents starts, in both languages, and what to tell a person instead.
    private static final String[][] ADVICE = {
        {"retry after 8:30", "réessayez après 8 h 30",
            "Try again after 8:30 a.m. Eastern, when Statistics Canada's daily update ends.",
            "Réessayez après 8 h 30 (heure de l'Est), à la fin de la mise à jour quotidienne de Statistique Canada."},
        {"do not retry; the publisher", "ne réessayez pas ; l'hôte",
            "The source refuses automated requests, so trying again will not help.",
            "La source refuse les requêtes automatisées : un nouvel essai n'y changera rien."},
        {"MapleStats itself is up", "MapleStats fonctionne",
            "MapleStats has paused this source after repeated failures: try again once that time has passed.",
            "MapleStats a suspendu cette source après des échecs répétés : réessayez une fois cette heure passée."},
        {"the source is down", "la source est hors service",
            "The source is down or slow: try again in a minute.",
            "La source est hors service ou lente : réessayez dans une minute."},
        {"correct the argument named above", "corrigez l'argument nommé", "", ""},
        {"check the identifier", "vérifiez l'identifiant",
            "To look for data by name, type maplestats find, or maplestats search for other sources, and its words.",
            "Pour chercher des données par leur nom, tapez maplestats find, ou maplestats search pour les autres sources,"
                + " et vos mots."},
        {"do not retry; the file", "ne réessayez pas ; le fichier",
            "The file is too large for this tool, so trying again will not help.",
            "Le fichier est trop volumineux pour cet outil : un nouvel essai n'y changera rien."},
        {"retry once", "réessayez une fois",
            "Try again; if it still fails, look for another tool with maplestats search.",
            "Réessayez ; si l'échec persiste, cherchez un autre outil avec maplestats search."},
        {"call search_tools", "appelez search_tools",
            "To look for a tool, type maplestats search and what you need.",
            "Pour chercher un outil, tapez maplestats search et ce qu'il vous faut."},
    };

    private static final Pattern FIX = Pattern.compile("\\s*(?:Fix|Solution)[\\s\u00a0\u202f]*: ");

    /** The server's general advice to AI agents, which ends an error, in words for a person typing in Stata. */
    private static String advised(String error) {
        Matcher fix = FIX.matcher(error);
        while (fix.find()) {
            String advice = error.substring(fix.end()).replaceAll("[\u00a0\u202f]", " ");
            for (String[] known : ADVICE) {
                if (advice.startsWith(known[0]) || advice.startsWith(known[1])) {
                    String said = Text.of(known[2], known[3]);
                    return error.substring(0, fix.start()) + (said.isEmpty() ? "" : "\n" + said);
                }
            }
        }
        return error;
    }

    // Names of methods of Statistics Canada's service, which mean nothing to who types a table number.
    private static final String METHOD = "\\b(?:getCubeMetadata|getCodeSets|getSeriesInfo\\w*|getData\\w*|getBulkVector\\w*"
            + "|getFullTable\\w*|getChanged\\w*|getAllCubesList\\w*)";

    /** The server also speaks to AI agents: leaves out its codes and what only they need to be told. */
    static String forPeople(String text) {
        String find = text.matches("(?s)\\[not_found\\].*'boc_get_observations'.*") && !text.contains("maplestats find") ? Text.of(
                "\nTo look for a Bank of Canada series by its name, type maplestats find and its words.",
                "\nPour chercher une série de la Banque du Canada par son nom, tapez maplestats find et ses mots.") : "";
        String said = advised(text).replaceFirst("^\\[[a-z_]+\\] ", "").replaceFirst("^Error calling tool '[^']*': ", "")
                .replaceFirst("^(Invalid input|Entrée invalide)([\\s\u00a0]?): [a-z0-9]+_[a-z0-9_]+[\\s\u00a0]?: ", "$1$2: ")
                .replaceAll(METHOD + "[\\s\u00a0]?: ", "")
                .replaceAll(METHOD, Text.of("Statistics Canada's service", "le service de Statistique Canada"))
                .replaceAll(" search_tools (with|avec) detail='full'[^.]*\\.", "")
                .replaceAll(" (If the data do not exist, say so; do not estimate them|Do not estimate it)\\.", "")
                .replaceAll(",? (see|voir) `failed`", "")

                // French puts a non-breaking space before the semicolon.
                .replaceAll(" (Today is|Nous sommes le) [0-9-]+[ \u00a0\u202f]?; [^.]*(date range|plage de dates)\\.", "").trim() + find;
        boolean began = text.replaceFirst("^\\[[a-z_]+\\] ", "").matches("(?s)" + METHOD + ".*");
        return began ? capital(said) : said;
    }

    static String capital(String text) {
        return text.isEmpty() ? text : text.substring(0, 1).toUpperCase(Locale.ROOT) + text.substring(1);
    }

    private static final Pattern CODE = Pattern.compile("^(?:Error calling tool '[^']*': )?\\[([a-z_]+)\\]");

    /** A tools/call result's value: structuredContent, unwrapped, or its text. */
    private static Object decode(Map<String, Object> result) {
        StringBuilder text = new StringBuilder();
        Json.array(result.get("content")).forEach(block -> text.append(Json.text(Json.object(block).get("text"))));
        if (Boolean.TRUE.equals(result.get("isError"))) {
            Matcher code = CODE.matcher(text);
            throw new MapleStatsException(MapleStatsException.TOOL,
                    text.length() == 0 ? "The tool returned an error." : forPeople(withoutSchema(text.toString())),
                    code.find() ? code.group(1) : "");
        }
        Object structured = result.get("structuredContent");
        Map<String, Object> meta = Json.object(Json.object(result.get("_meta")).get("fastmcp"));
        if (Boolean.TRUE.equals(meta.get("wrap_result")) && Json.object(structured).containsKey("result")) {
            return Json.object(structured).get("result");
        }
        if (structured != null) {
            return structured;
        }
        try {
            return Json.parse(text.toString());
        } catch (IllegalArgumentException error) {
            return text.toString();
        }
    }

    // Operations ----------------------------------------------------------------

    /** Tools that match a query, best first; detail is "brief" or "full". */
    public List<Object> search(String query, String detail) {
        return Json.array(call("search_tools", map("query", query, "detail", detail)));
    }

    /** One tool's listing (name, description, inputSchema), kept for the session. */
    public Map<String, Object> describe(String tool) {
        if (!tool.matches("\\S+") || tool.contains("(")) {
            throw new MapleStatsException(MapleStatsException.SYNTAX,
                    Text.of(
                    "\"" + tool + "\" is not a tool's name; type a comma between the tool and its options",
                    "\"" + tool + "\" n'est pas le nom d'un outil; mettez une virgule entre l'outil et ses options"));
        }
        Map<String, Object> listing = direct.listing(tool);
        if (listing != null) {
            return listing;
        }
        if (!tools.containsKey(tool)) {
            for (Object found : search(tool, "full")) {
                if (tool.equals(Json.object(found).get("name"))) {
                    tools.put(tool, Json.object(found));
                }
            }
        }
        if (!tools.containsKey(tool)) {
            throw new MapleStatsException(MapleStatsException.SYNTAX,
                    Text.of(
                    "No tool named " + tool + ". Find one with: maplestats search \"what you need\"",
                    "Aucun outil nommé " + tool + ". Cherchez-en un avec : maplestats search \"ce qu'il vous faut\""));
        }
        return tools.get(tool);
    }

    /** The options typed as this tool's arguments. */
    public Map<String, Object> arguments(String tool, String options) {
        Map<String, Object> schema = Json.object(describe(tool).get("inputSchema"));
        Map<String, Object> out = Options.arguments(Options.parse(options), schema);
        if (Json.object(schema.get("properties")).containsKey("lang")) {
            out.computeIfPresent("lang", (name, value) -> Json.text(value).toLowerCase(Locale.ROOT));
        }
        if (Text.french && !out.containsKey("lang") && Json.object(schema.get("properties")).containsKey("lang")) {
            out.put("lang", "fr");
        }
        return out;
    }

    /** A tool's full result: rows as objects and the whole provenance. */
    public Object run(String tool, Map<String, Object> arguments) {
        if (direct.handles(tool, arguments)) {
            return direct.run(tool, arguments);
        }

        // The server's default detail, "brief", writes six or more rows as one CSV text block.
        return call("call_tool", map("name", tool, "arguments", arguments, "detail", "full"));
    }

    public Map<String, Object> plan(String question, String lang) {
        return Json.object(call("plan_query", map("question", question, "lang", lang)));
    }

    /** A script that fetches the same data straight from the publisher. */
    public Map<String, Object> code(String tool, Map<String, Object> arguments, String language) {
        return Json.object(run("reproduce_code", map(
                "tool_name", tool,
                "arguments", arguments,
                "language", language,
                "lang", arguments.getOrDefault("lang", "en"))));
    }
}
