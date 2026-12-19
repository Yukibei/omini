import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.UUID;

// 用公开合成输入隔离传输协议差异，不读取工单或执行 SQL。
public class TransportProbe {
    public static void main(String[] args) throws Exception {
        UUID id = UUID.randomUUID();
        String body = """
                {"run_id":"%1$s","ticket_id":"%1$s","revision_id":"%1$s",
                 "trace_id":"%1$s","attempt_number":1,"attempt_token":"%1$s",
                 "business_id":"demo","dialect":"tidb","target_environment":"isolated",
                 "sql_text":"SELECT 1","business_context":"transport diagnostic",
                 "rule_version":"rules_05","skill_version":"sql-risk-review-v1",
                 "model_profile":"disabled","deadline_at":"%2$s"}
                """.formatted(id, OffsetDateTime.now(ZoneOffset.UTC).plusMinutes(1));
        for (HttpClient.Version version : HttpClient.Version.values()) {
            try (HttpClient client = HttpClient.newBuilder().version(version)
                    .connectTimeout(Duration.ofSeconds(3)).build()) {
                HttpRequest request = HttpRequest.newBuilder(URI.create("http://127.0.0.1:8001/v1/review"))
                        .timeout(Duration.ofSeconds(5)).header("Content-Type", "application/json")
                        .POST(HttpRequest.BodyPublishers.ofString(body)).build();
                HttpResponse<String> response = client.send(request, HttpResponse.BodyHandlers.ofString());
                System.out.printf("preferred=%s actual=%s status=%d parser_reached=%s%n",
                        version, response.version(), response.statusCode(),
                        response.body().contains("RULES_ONLY"));
            }
        }
    }
}
