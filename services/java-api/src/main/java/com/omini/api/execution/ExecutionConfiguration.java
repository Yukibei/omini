package com.omini.api.execution;

import java.net.URI;
import java.net.http.HttpClient;
import java.time.Clock;
import java.time.Duration;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.Validator;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.EnableScheduling;

@Configuration
@EnableScheduling
public class ExecutionConfiguration {
    @Bean
    public PythonReviewClient pythonReviewClient(ObjectMapper json, Validator validator,
            @Value("${omini.review.python-url:http://127.0.0.1:8001/v1/review}") URI endpoint) {
        if (!"http".equals(endpoint.getScheme()) && !"https".equals(endpoint.getScheme())) {
            throw new IllegalArgumentException("Python endpoint must use HTTP or HTTPS");
        }
        HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3))
                // Uvicorn 不支持 h2c 升级，升级请求可能在读取正文前被拒绝。
                .version(HttpClient.Version.HTTP_1_1)
                .followRedirects(HttpClient.Redirect.NEVER).build();
        return new PythonReviewClient(http, json, endpoint, Clock.systemUTC(), validator);
    }
}
