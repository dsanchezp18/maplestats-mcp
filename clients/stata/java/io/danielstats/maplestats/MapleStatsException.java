package io.danielstats.maplestats;

/** A tool, protocol or connection error, with the Stata return code to exit with. */
public final class MapleStatsException extends RuntimeException {
    private static final long serialVersionUID = 1L;

    public static final int BREAK = 1;
    public static final int SYNTAX = 198;
    public static final int TOOL = 498;
    public static final int CONNECTION = 677;

    public final int rc;

    /** The server's code for a tool's error, such as invalid_input, or "". */
    public final String code;

    public MapleStatsException(int rc, String message) {
        this(rc, message, "");
    }

    public MapleStatsException(int rc, String message, String code) {
        super(message);
        this.rc = rc;
        this.code = code;
    }
}
