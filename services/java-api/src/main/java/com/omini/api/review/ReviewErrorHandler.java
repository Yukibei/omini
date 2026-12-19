package com.omini.api.review;

import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.transaction.TransactionException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.MissingRequestHeaderException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.HandlerMethodValidationException;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;

@RestControllerAdvice(assignableTypes = ReviewController.class)
public class ReviewErrorHandler {
    private static final Logger LOG = LoggerFactory.getLogger(ReviewErrorHandler.class);

    public record ApiError(String code, String message, UUID errorId) {}

    @ExceptionHandler(ReviewException.class)
    public ResponseEntity<ApiError> business(ReviewException exception) {
        return response(exception.status(), exception.code(), exception.getMessage());
    }

    @ExceptionHandler({MethodArgumentNotValidException.class, HttpMessageNotReadableException.class,
            MissingRequestHeaderException.class, MethodArgumentTypeMismatchException.class,
            HandlerMethodValidationException.class})
    public ResponseEntity<ApiError> validation(Exception exception) {
        return response(HttpStatus.BAD_REQUEST, "INVALID_REQUEST", "请求字段、类型或幂等键不符合接口约定");
    }

    @ExceptionHandler({DataAccessException.class, TransactionException.class})
    public ResponseEntity<ApiError> database(Exception exception) {
        UUID errorId = UUID.randomUUID();
        // 驱动异常可能包含 SQL 参数；日志只保留定位编号和异常类型。
        LOG.error("database_operation_failed error_id={} type={}", errorId, exception.getClass().getSimpleName());
        return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                .body(new ApiError("DATABASE_OPERATION_FAILED", "数据库操作未完成，请保留原幂等键重试", errorId));
    }

    private static ResponseEntity<ApiError> response(HttpStatus status, String code, String message) {
        return ResponseEntity.status(status).body(new ApiError(code, message, UUID.randomUUID()));
    }
}
