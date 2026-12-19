package com.omini.api.review;

import org.springframework.http.HttpStatus;

public class ReviewException extends RuntimeException {
    private final HttpStatus status;
    private final String code;

    private ReviewException(HttpStatus status, String code, String message) {
        super(message);
        this.status = status;
        this.code = code;
    }

    public static ReviewException notFound() {
        return new ReviewException(HttpStatus.NOT_FOUND, "NOT_FOUND", "当前业务范围内未找到记录");
    }

    public static ReviewException conflict(String code, String message) {
        return new ReviewException(HttpStatus.CONFLICT, code, message);
    }

    public static ReviewException invalidKey() {
        return new ReviewException(HttpStatus.BAD_REQUEST, "INVALID_IDEMPOTENCY_KEY",
                "Idempotency-Key 必须为 1–128 位可打印 ASCII 字符且不含空白");
    }

    public HttpStatus status() { return status; }
    public String code() { return code; }
}
