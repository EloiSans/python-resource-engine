# resource-engine-aws

AWS services for Resource Engine, on `aiobotocore`. Each service is an extra
and a module:

- `[sqs]`: `SqsMessagePublisher` and the consumer source `SqsMessageSource`.
- `[sns]`: `SnsMessagePublisher`.
- `[eventbridge]`: `EventBridgePublisher`.
- `[ses]`: `SesEmailSender`, and `parse_ses` for bounce notifications.
- `[athena]`: `AthenaEngine`, data-lake views.
- `[dynamodb]`: `DynamoDbStore`, a NoSQL repository.

`all` installs every one. Tested against the official AWS Emulator.

For document storage on S3 (AWS S3, MinIO, Garage, R2), use
`resource-engine-s3`: S3 is a protocol many vendors implement, so it has its
own package ([naming and packaging](https://github.com/EloiSans/python-resource-engine/blob/main/docs/adapters.md#naming-and-packaging)).

See the [adapter catalogue](https://github.com/EloiSans/python-resource-engine/blob/main/docs/adapters.md). Part of [Resource Engine](https://github.com/EloiSans/python-resource-engine#readme).
