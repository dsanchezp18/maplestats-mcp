package io.danielstats.maplestats;

import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.function.Supplier;
import java.util.regex.Pattern;

/**
 * Requests to a publisher's own service: no faster than its limit, tried again only when the failure
 * may pass, and never around a refusal. Menus, metadata and code lists are kept for an hour.
 */
final class Publisher {
    private static final Set<Integer> PASSING = Set.of(429, 500, 502, 503, 504);
    private static final Duration TIMEOUT = Duration.ofSeconds(120);
    private static final long KEPT = Duration.ofHours(1).toNanos();

    // What a page that only a person in a browser can pass says of itself.
    private static final Pattern CHALLENGE = Pattern.compile(
            "Just a moment|<title[^>]*>[^<]{0,120}?(Security Check|V(é|&eacute;|e)rification de s(é|&eacute;|e)curit(é|&eacute;|e))",
            Pattern.CASE_INSENSITIVE);

    // The same in the title of a page that comes with another status, even 200.
    private static final Pattern CHALLENGE_TITLE = Pattern.compile("<title[^>]*>[^<]{0,120}?(Just a moment|Attention Required|captcha"
            + "|Security Check|V(é|&eacute;|e)rification de s(é|&eacute;|e)curit(é|&eacute;|e))", Pattern.CASE_INSENSITIVE);

    private final Client client;
    private final String name;
    private final String nameFr;
    private final double perSecond;
    private final double most;
    private double allowed;
    private long counted = System.nanoTime();
    private HttpClient http = null;
    private final Map<String, Object[]> kept = new HashMap<>();
    private final Set<String> refusing = new HashSet<>();

    /** At most `perSecond` requests a second, after a first burst of `most`. */
    Publisher(Client client, String name, String nameFr, double perSecond, double most) {
        this.client = client;
        this.name = name;
        this.nameFr = nameFr;
        this.perSecond = perSecond;
        this.most = most;
        this.allowed = most;
    }

    /** What `read` gives, from memory when it was read in the last hour. */
    @SuppressWarnings("unchecked")
    <T> T kept(String key, Supplier<T> read) {
        Object[] entry = kept.get(key);
        if (entry == null || System.nanoTime() - (long) entry[0] > KEPT) {
            entry = new Object[] {System.nanoTime(), read.get()};
            kept.put(key, entry);
        }
        return (T) entry[1];
    }

    static String encode(String text) {
        return URLEncoder.encode(text, StandardCharsets.UTF_8).replace("+", "%20");
    }

    /** A query string of names and values, or "" for none. */
    static String query(Map<String, Object> parameters) {
        StringBuilder out = new StringBuilder();
        parameters.forEach((key, value) -> out.append(out.length() == 0 ? "?" : "&").append(encode(key)).append('=')
                .append(encode(Json.text(value))));
        return out.toString();
    }

    private void takeTurn() {
        long now = System.nanoTime();
        allowed = Math.min(most, allowed + (now - counted) / 1e9 * perSecond);
        counted = now;
        if (allowed < 1) {
            client.pause((1 - allowed) / perSecond);
            allowed = 1;
            counted = System.nanoTime();
        }
        allowed--;
    }

    /**
     * The answer to a GET, or to a POST of `body`. Any status but those of a refusal or a proxy comes
     * back, for the caller to say what it means.
     */
    HttpResponse<byte[]> send(String address, String type, String body, Words w) {
        URI uri = URI.create(address);
        String host = uri.getHost();
        if (refusing.contains(host)) {
            throw refused(host, address, w);
        }
        HttpRequest.Builder request = HttpRequest.newBuilder(uri).header("user-agent", "maplestats-stata/" + Client.VERSION)
                .header("accept", "*/*");
        if (body == null) {
            request.GET();
        } else {
            request.header("content-type", type).POST(HttpRequest.BodyPublishers.ofString(body));
        }
        for (int attempt = 1;; attempt++) {
            takeTurn();

            // A failed request is sent again on a new connection, which may reach another of its machines.
            if (http == null || attempt > 1) {
                http = Client.connect(address);
            }
            HttpResponse<byte[]> response;
            try {
                response = client.await(http.sendAsync(request.build(), HttpResponse.BodyHandlers.ofByteArray()),
                        uri.getScheme() + "://" + host, TIMEOUT);
            } catch (MapleStatsException error) {
                if (error.rc != MapleStatsException.CONNECTION || attempt == 3) {
                    throw error;
                }
                client.pause(attempt);
                continue;
            }
            int status = response.statusCode();
            if (challenge(response)) {
                refusing.add(host);
                throw refused(host, address, w);
            }
            if (status == 407) {
                throw Client.proxy();
            }
            if (!PASSING.contains(status) || attempt == 3) {
                return response;
            }
            client.pause(wait(response, attempt));
        }
    }

    /** Seconds to wait: those the publisher asks for, up to 30, else 1 and then 2. */
    private static double wait(HttpResponse<byte[]> response, int attempt) {
        String asked = response.headers().firstValue("retry-after").orElse("");
        return asked.matches("[0-9]{1,4}") ? Math.max(attempt, Math.min(30, Integer.parseInt(asked))) : attempt;
    }

    private static boolean challenge(HttpResponse<byte[]> response) {
        if (response.headers().firstValue("cf-mitigated").orElse("").equalsIgnoreCase("challenge")) {
            return true;
        }
        byte[] body = response.body();
        String start = new String(body, 0, Math.min(body.length, 4096), StandardCharsets.UTF_8);
        return (response.statusCode() == 403 ? CHALLENGE : CHALLENGE_TITLE).matcher(start).find();
    }

    private MapleStatsException refused(String host, String address, Words w) {
        return w.fail(Words.UNAVAILABLE,
                name + " (" + host + ") answered with a check that only a person in a browser can pass (a captcha), and"
                        + " maplestats does not get around it. Fix: try again later, or open " + address + " in a browser.",
                nameFr + " (" + host + ") a répondu par une vérification que seule une personne avec un navigateur peut"
                        + " passer (un captcha), et maplestats ne la contourne pas. Solution : réessayez plus tard, ou ouvrez "
                        + address + " dans un navigateur.");
    }

    /** An answer that is not JSON, such as a network's own sign-in page. */
    Object json(HttpResponse<byte[]> response, String what, Words w) {
        try {
            return Json.parse(new String(response.body(), StandardCharsets.UTF_8));
        } catch (IllegalArgumentException error) {
            throw w.fail(Words.BAD_ANSWER,
                    what + ": the answer is not valid JSON. The network may need a sign-in in a browser first.",
                    what + " : la réponse n'est pas du JSON valide. Le réseau demande peut-être d'abord une connexion dans un"
                            + " navigateur.");
        }
    }
}
