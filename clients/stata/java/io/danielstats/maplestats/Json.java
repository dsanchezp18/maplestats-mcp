package io.danielstats.maplestats;

import java.math.BigDecimal;
import java.math.BigInteger;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * JSON text to Java values and back, since the JDK has no JSON library.
 *
 * <p>Objects are LinkedHashMap (the server's field order is the column order), arrays are
 * ArrayList, numbers are Long, BigInteger or Double, and null is null.
 */
public final class Json {
    // Compiled once: a long result holds millions of numbers.
    private static final Pattern NUMBER = Pattern.compile("-?(?:0|[1-9][0-9]*)(\\.[0-9]+)?([eE][+-]?[0-9]+)?");

    private final String text;
    private int at = 0;

    private Json(String text) {
        this.text = text;
    }

    public static Object parse(String text) {
        Json json = new Json(text);
        Object value = json.value();
        json.space();
        if (json.at != text.length()) {
            throw json.bad();
        }
        return value;
    }

    /** The value as an object, or an empty one when it is anything else. */
    @SuppressWarnings("unchecked")
    public static Map<String, Object> object(Object value) {
        return value instanceof Map ? (Map<String, Object>) value : new LinkedHashMap<>();
    }

    /** The value as an array, or an empty one when it is anything else. */
    @SuppressWarnings("unchecked")
    public static List<Object> array(Object value) {
        return value instanceof List ? (List<Object>) value : new ArrayList<>();
    }

    /** The value as text, or "" for null; decimals as 12345678.5, not Java's 1.23456785E7. */
    public static String text(Object value) {
        if (value instanceof Double && !((Double) value).isInfinite()) {
            return new BigDecimal(value.toString()).toPlainString();
        }
        return value == null ? "" : value.toString();
    }

    // Reading ----------------------------------------------------------------

    private IllegalArgumentException bad() {
        return new IllegalArgumentException("Not valid JSON at character " + (at + 1));
    }

    private void space() {
        while (at < text.length() && " \t\r\n".indexOf(text.charAt(at)) >= 0) {
            at++;
        }
    }

    private boolean take(char expected) {
        space();
        if (at < text.length() && text.charAt(at) == expected) {
            at++;
            return true;
        }
        return false;
    }

    private void need(char expected) {
        if (!take(expected)) {
            throw bad();
        }
    }

    private Object word(String word, Object value) {
        if (!text.startsWith(word, at)) {
            throw bad();
        }
        at += word.length();
        return value;
    }

    private Object value() {
        space();
        if (at >= text.length()) {
            throw bad();
        }
        switch (text.charAt(at)) {
            case '{':
                return readObject();
            case '[':
                return readArray();
            case '"':
                return readString();
            case 't':
                return word("true", Boolean.TRUE);
            case 'f':
                return word("false", Boolean.FALSE);
            case 'n':
                return word("null", null);
            default:
                return readNumber();
        }
    }

    private Map<String, Object> readObject() {
        Map<String, Object> out = new LinkedHashMap<>();
        need('{');
        if (take('}')) {
            return out;
        }
        do {
            space();
            String key = readString();
            need(':');
            out.put(key, value());
        } while (take(','));
        need('}');
        return out;
    }

    private List<Object> readArray() {
        List<Object> out = new ArrayList<>();
        need('[');
        if (take(']')) {
            return out;
        }
        do {
            out.add(value());
        } while (take(','));
        need(']');
        return out;
    }

    private String readString() {
        need('"');
        StringBuilder out = new StringBuilder();
        while (at < text.length()) {
            char c = text.charAt(at++);
            if (c == '"') {
                return out.toString();
            }
            if (c != '\\') {
                out.append(c);
                continue;
            }
            if (at >= text.length()) {
                break;
            }
            char escaped = text.charAt(at++);
            int simple = "bfnrt".indexOf(escaped);
            if (simple >= 0) {
                out.append("\b\f\n\r\t".charAt(simple));
            } else if (escaped == 'u' && at + 4 <= text.length()) {
                try {
                    out.append((char) Integer.parseInt(text.substring(at, at + 4), 16));
                } catch (NumberFormatException error) {
                    throw bad();
                }
                at += 4;
            } else if ("\"\\/".indexOf(escaped) >= 0) {
                out.append(escaped);
            } else {
                throw bad();
            }
        }
        throw bad();
    }

    private Object readNumber() {
        int start = at;
        while (at < text.length() && "+-0123456789.eE".indexOf(text.charAt(at)) >= 0) {
            at++;
        }
        String number = text.substring(start, at);
        Matcher parts = NUMBER.matcher(number);
        if (!parts.matches()) {
            at = start;
            throw bad();
        }
        if (parts.group(1) == null && parts.group(2) == null) {
            BigInteger whole = new BigInteger(number);
            return whole.bitLength() < 64 ? (Object) whole.longValue() : whole;
        }
        return Double.valueOf(number);
    }

    // Writing ----------------------------------------------------------------

    /** Compact JSON with ", " and ": ", as Python's json.dumps writes it. */
    public static String write(Object value) {
        StringBuilder out = new StringBuilder();
        write(value, out);
        return out.toString();
    }

    private static void write(Object value, StringBuilder out) {
        if (value instanceof Map) {
            String separator = "";
            out.append('{');
            for (Map.Entry<String, Object> entry : object(value).entrySet()) {
                out.append(separator);
                quote(entry.getKey(), out);
                out.append(": ");
                write(entry.getValue(), out);
                separator = ", ";
            }
            out.append('}');
        } else if (value instanceof List) {
            String separator = "";
            out.append('[');
            for (Object item : array(value)) {
                out.append(separator);
                write(item, out);
                separator = ", ";
            }
            out.append(']');
        } else if (value instanceof String) {
            quote((String) value, out);
        } else {
            out.append(value);
        }
    }

    private static void quote(String value, StringBuilder out) {
        out.append('"');
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            int simple = "\b\f\n\r\t".indexOf(c);
            if (simple >= 0) {
                out.append('\\').append("bfnrt".charAt(simple));
            } else if (c == '"' || c == '\\') {
                out.append('\\').append(c);
            } else if (c < ' ') {
                out.append(String.format("\\u%04x", (int) c));
            } else {
                out.append(c);
            }
        }
        out.append('"');
    }
}
