package io.danielstats.maplestats;

import java.math.BigInteger;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Rows as Stata variables: a valid name, a label, and numeric or string values. */
public final class Frame {
    private static final int MAX_NAME = 32;

    // Largest whole number a Stata double holds exactly.
    private static final long MAX_EXACT = 9007199254740992L;

    private static final Set<String> RESERVED = new HashSet<>(Arrays.asList(
            "byte", "double", "float", "if", "in", "int", "long", "strl", "using", "with"));

    /** One variable. Values are Double or null when numeric, String or null otherwise. */
    public static final class Column {
        public final String name;
        public final String source;
        public final boolean numeric;
        public final List<Object> values = new ArrayList<>();

        private Column(String name, String source, boolean numeric) {
            this.name = name;
            this.source = source;
            this.numeric = numeric;
        }
    }

    public final List<Column> columns = new ArrayList<>();
    public final int rows;

    public Frame(List<Map<String, Object>> records) {
        rows = records.size();
        Set<String> sources = new LinkedHashSet<>();
        records.forEach(record -> sources.addAll(record.keySet()));
        List<String> names = variableNames(Tidy.cleanNames(sources));
        int position = 0;
        for (String source : sources) {
            boolean numeric = isNumeric(records, source);
            Column column = new Column(names.get(position++), source, numeric);
            for (Map<String, Object> record : records) {
                Object value = record.get(source);
                column.values.add(value == null ? null : numeric ? number(value) : value.toString());
            }
            columns.add(column);
        }
    }

    /** Names Stata accepts: 32 characters at most, no leading digit, no reserved word. */
    static List<String> variableNames(List<String> names) {
        Set<String> taken = new LinkedHashSet<>();
        for (String name : names) {
            String valid = Character.isDigit(name.charAt(0)) ? "_" + name : name;
            valid = RESERVED.contains(valid) || valid.matches("str[0-9]+") ? valid + "_" : valid;
            String candidate = cut(valid, MAX_NAME);
            for (int number = 2; !taken.add(candidate); number++) {
                String suffix = "_" + number;
                candidate = cut(valid, MAX_NAME - suffix.length()) + suffix;
            }
        }
        return new ArrayList<>(taken);
    }

    private static String cut(String name, int length) {
        return name.length() <= length ? name : name.substring(0, length);
    }

    /**
     * Whether every value is a number, or every value is true or false.
     *
     * <p>A column that is null on every row is numeric, so it appends to the same column when a
     * later call has values. Whole numbers too long for a double stay text.
     */
    private static boolean isNumeric(List<Map<String, Object>> records, String source) {
        boolean numbers = true;
        boolean booleans = true;
        for (Map<String, Object> record : records) {
            Object value = record.get(source);
            if (value != null) {
                boolean tooLong = value instanceof BigInteger
                        || value instanceof Long && Math.abs((Long) value) > MAX_EXACT;
                numbers &= value instanceof Number && !tooLong;
                booleans &= value instanceof Boolean;
            }
        }
        return numbers || booleans;
    }

    private static Double number(Object value) {
        return value instanceof Boolean ? ((Boolean) value ? 1.0 : 0.0) : ((Number) value).doubleValue();
    }
}
