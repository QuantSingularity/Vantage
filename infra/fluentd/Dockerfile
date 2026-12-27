FROM fluent/fluentd:v1.20-debian-1

USER root
# The Elasticsearch client major version must match the server major version.
RUN gem install elasticsearch -v 8.13.0 --no-document \
  && gem install fluent-plugin-elasticsearch -v 5.4.3 --conservative --no-document \
  && gem install fluent-plugin-multi-format-parser -v 1.1.0 --conservative --no-document \
  && gem install fluent-plugin-record-modifier -v 2.2.0 --conservative --no-document \
  && mkdir -p /var/log/fluentd/buffer \
  && chown -R fluent:fluent /var/log/fluentd
USER fluent
