package com.omini.api.execution;

import java.io.IOException;
import java.net.http.HttpResponse;
import java.nio.ByteBuffer;
import java.util.List;
import java.util.concurrent.CompletionStage;
import java.util.concurrent.Flow;

final class BoundedBodySubscriber implements HttpResponse.BodySubscriber<byte[]> {
    private final HttpResponse.BodySubscriber<byte[]> delegate = HttpResponse.BodySubscribers.ofByteArray();
    private Flow.Subscription subscription;
    private int remaining = 1024 * 1024;
    private boolean done;

    static final class BodyTooLarge extends IOException {}

    @Override public CompletionStage<byte[]> getBody() { return delegate.getBody(); }
    @Override public void onSubscribe(Flow.Subscription subscription) {
        this.subscription = subscription;
        delegate.onSubscribe(subscription);
    }
    @Override public void onNext(List<ByteBuffer> buffers) {
        if (done) { return; }
        for (ByteBuffer buffer : buffers) {
            if (buffer.remaining() > remaining) {
                done = true;
                subscription.cancel();
                delegate.onError(new BodyTooLarge());
                return;
            }
            remaining -= buffer.remaining();
        }
        delegate.onNext(buffers);
    }
    @Override public void onError(Throwable error) {
        if (!done) { done = true; delegate.onError(error); }
    }
    @Override public void onComplete() {
        if (!done) { done = true; delegate.onComplete(); }
    }
}
