package io.danielstats.maplestats;

import java.math.BigDecimal;
import java.math.MathContext;
import java.math.RoundingMode;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

/**
 * The text that goes with data read straight from a publisher, worded and spaced as the MapleStats
 * server words it, in the language of the call.
 */
final class Words {
    static final String INVALID = "invalid_input";
    static final String NOT_FOUND = "not_found";
    static final String BAD_ANSWER = "upstream_error";
    static final String UNAVAILABLE = "upstream_unavailable";
    static final String LOCKED = "data_locked";

    private static final char NBSP = '\u00a0';
    private static final Pattern SPACE_BEFORE = Pattern.compile(" ([:;?!%»])");
    private static final Pattern WEB = Pattern.compile("https?://\\S+");
    private static final Pattern MISSING_BEFORE = Pattern.compile("(?U)(?<=[\\w)\\]»'\"])([;?!]+)(?=\\s|$)");
    private static final Pattern MISSING_PERCENT = Pattern.compile("(?<=\\d)%(?=\\s|$|[.,;)])");

    final boolean french;

    Words(boolean french) {
        this.french = french;
    }

    /** French keeps its spaces before : ; ? ! % and » from breaking. */
    static String spaced(String text) {
        return SPACE_BEFORE.matcher(text).replaceAll(NBSP + "$1").replace("« ", "«" + NBSP);
    }

    private static String missing(String text) {
        return MISSING_PERCENT.matcher(MISSING_BEFORE.matcher(text).replaceAll(" $1")).replaceAll(" %");
    }

    /** spaced(), plus the space that a mark lacks altogether, except inside a web address. */
    private static String completed(String text) {
        StringBuilder out = new StringBuilder();
        Matcher web = WEB.matcher(text);
        int at = 0;
        while (web.find()) {
            out.append(missing(text.substring(at, web.start()))).append(web.group());
            at = web.end();
        }
        return spaced(out.append(missing(text.substring(at))).toString());
    }

    String say(String en, String fr) {
        return french ? spaced(fr) : en;
    }

    String pick(String en, String fr) {
        return french ? completed(fr) : en;
    }

    /** The publisher's own text: French, or English when it has no French. */
    String own(Object en, Object fr) {
        String text = french ? Json.text(fr) : "";
        return text.isEmpty() ? Json.text(en) : text;
    }

    // Errors ------------------------------------------------------------------

    static MapleStatsException error(String code, String message) {
        return new MapleStatsException(MapleStatsException.TOOL, message, code);
    }

    MapleStatsException fail(String code, String en, String fr) {
        return error(code, say(en, fr));
    }

    /** As fail(), with what kind of error it is before the French. */
    MapleStatsException typed(String code, String en, String fr) {
        return error(code, french ? spaced(template(code, fr)) : en);
    }

    private static String template(String code, String detail) {
        switch (code) {
            case INVALID:
                return "Entrée invalide : " + detail;
            case NOT_FOUND:
                return "Aucune correspondance trouvée : " + detail;
            case BAD_ANSWER:
                return "La source amont a renvoyé une réponse inattendue : " + detail;
            case UNAVAILABLE:
                return "La source amont est temporairement inaccessible : " + detail;
            default:
                return detail;
        }
    }

    /** Errors of the publisher's side, which cost only the notes when it is the notes being read. */
    static boolean soft(MapleStatsException error) {
        return List.of(NOT_FOUND, BAD_ANSWER, UNAVAILABLE, LOCKED).contains(error.code);
    }

    // Values in a sentence ------------------------------------------------------

    /** Quoted as the server quotes a value: 'text', or "it's". */
    static String quote(String value) {
        char mark = value.contains("'") && !value.contains("\"") ? '"' : '\'';
        String text = value.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t");
        return mark + (mark == '\'' ? text.replace("'", "\\'") : text) + mark;
    }

    static String quote(List<?> values) {
        return values.stream().map(v -> v instanceof Number ? v.toString() : quote(Json.text(v)))
                .collect(Collectors.joining(", ", "[", "]"));
    }

    /** 60,000, or 60 000 in French. */
    String count(long number) {
        String text = String.format(Locale.ROOT, "%,d", number);
        return french ? text.replace(',', NBSP) : text;
    }

    /** Six significant digits at most, as in 1.3917 or 8.6e-05. */
    String shortNumber(double value) {
        String text;
        if (value == 0) {
            text = "0";
        } else {
            BigDecimal rounded = new BigDecimal(value).round(new MathContext(6, RoundingMode.HALF_EVEN)).stripTrailingZeros();
            int exponent = rounded.precision() - rounded.scale() - 1;
            text = exponent >= -4 && exponent < 6 ? rounded.toPlainString()
                    : rounded.movePointLeft(exponent).stripTrailingZeros().toPlainString()
                            + String.format(Locale.ROOT, "e%s%02d", exponent < 0 ? "-" : "+", Math.abs(exponent));
        }
        return french ? text.replace('.', ',') : text;
    }

    /** The notes as one text of sentences, or null when there is none. */
    static String join(String... notes) {
        StringBuilder out = new StringBuilder();
        for (String note : notes) {
            if (note != null && !note.trim().isEmpty()) {
                out.append(out.length() == 0 ? "" : " ").append(note.trim().replaceFirst("\\.+$", "")).append('.');
            }
        }
        return out.length() == 0 ? null : out.toString();
    }
}
