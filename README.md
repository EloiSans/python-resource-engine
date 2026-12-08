# Repository Coverage

[Full report](https://htmlpreview.github.io/?https://github.com/EloiSans/python-resource-engine/blob/python-coverage-comment-action-data/htmlcov/index.html)

| Name                                                                                                     |    Stmts |     Miss |   Branch |   BrPart |   Cover |   Missing |
|--------------------------------------------------------------------------------------------------------- | -------: | -------: | -------: | -------: | ------: | --------: |
| adapters/resource-engine-aws/src/resource\_engine\_aws/\_\_init\_\_.py                                   |       11 |        1 |        2 |        1 |     85% |        39 |
| adapters/resource-engine-aws/src/resource\_engine\_aws/\_sql.py                                          |       20 |        7 |       12 |        6 |     59% |12, 14, 16, 18, 20-21, 23 |
| adapters/resource-engine-aws/src/resource\_engine\_aws/athena.py                                         |       91 |       13 |       36 |        4 |     82% |43, 46-52, 98, 113-114, 147-148 |
| adapters/resource-engine-aws/src/resource\_engine\_aws/dynamodb.py                                       |      175 |       17 |       60 |       12 |     88% |56, 60, 67, 69, 71, 84, 88, 90, 124, 160-161, 198, 201-202, 226-227, 273-\>272, 276 |
| adapters/resource-engine-aws/src/resource\_engine\_aws/eventbridge.py                                    |       36 |        4 |       10 |        0 |     91% |     63-66 |
| adapters/resource-engine-aws/src/resource\_engine\_aws/ses.py                                            |       60 |        9 |       18 |        3 |     82% |73, 74-\>79, 94-95, 114-115, 145-151 |
| adapters/resource-engine-aws/src/resource\_engine\_aws/sns.py                                            |       36 |        9 |        8 |        3 |     73% |50-51, 63-66, 68-69, 71 |
| adapters/resource-engine-aws/src/resource\_engine\_aws/sqs.py                                            |       38 |        7 |        8 |        2 |     80% |72-75, 77-78, 80 |
| adapters/resource-engine-aws/src/resource\_engine\_aws/sqs\_source.py                                    |       47 |        6 |        6 |        1 |     87% |23-24, 28-29, 80-81 |
| adapters/resource-engine-azure/src/resource\_engine\_azure/\_\_init\_\_.py                               |        9 |        1 |        2 |        1 |     82% |        33 |
| adapters/resource-engine-azure/src/resource\_engine\_azure/blob.py                                       |       98 |       13 |       14 |        3 |     86% |70, 94-95, 96-\>98, 104, 121-122, 133-134, 151-152, 165-166, 174 |
| adapters/resource-engine-azure/src/resource\_engine\_azure/cosmos.py                                     |      224 |       29 |       76 |       11 |     86% |69, 71, 76, 86, 112-115, 117-118, 132, 136-137, 151, 153, 175, 217-218, 231, 259-260, 277, 321-324, 343-345 |
| adapters/resource-engine-azure/src/resource\_engine\_azure/eventgrid.py                                  |       62 |        2 |       16 |        1 |     96% |86-\>88, 106-107 |
| adapters/resource-engine-azure/src/resource\_engine\_azure/graph.py                                      |       59 |        7 |       14 |        6 |     79% |44-45, 47, 64-67, 117-\>119, 119-\>121, 121-\>123, 124-\>126, 126-\>136 |
| adapters/resource-engine-azure/src/resource\_engine\_azure/servicebus.py                                 |       36 |        1 |        8 |        1 |     95% |        60 |
| adapters/resource-engine-azure/src/resource\_engine\_azure/servicebus\_source.py                         |       34 |        2 |       10 |        2 |     91% |    15, 17 |
| adapters/resource-engine-cedar/src/resource\_engine\_cedar/engine.py                                     |      137 |       11 |       56 |        9 |     90% |33, 42, 47, 93-94, 124-\>126, 154, 163-164, 179-180, 190-\>188, 205 |
| adapters/resource-engine-cedar/src/resource\_engine\_cedar/schema.py                                     |      118 |        6 |       60 |        5 |     94% |52, 73-74, 106, 111, 115 |
| adapters/resource-engine-cedar/src/resource\_engine\_cedar/translate.py                                  |      148 |       26 |       84 |       17 |     79% |66, 79, 83, 110, 116, 122, 128, 139, 141-143, 148, 151, 165, 168, 172, 174, 183, 189-194, 203-204 |
| adapters/resource-engine-content/src/resource\_engine\_content/\_\_init\_\_.py                           |        7 |        1 |        2 |        1 |     78% |        24 |
| adapters/resource-engine-content/src/resource\_engine\_content/clamav.py                                 |       75 |        3 |       14 |        1 |     96% |68, 72, 112 |
| adapters/resource-engine-content/src/resource\_engine\_content/gotenberg.py                              |       28 |        2 |        0 |        0 |     93% |     72-73 |
| adapters/resource-engine-content/src/resource\_engine\_content/tika.py                                   |       44 |        2 |        8 |        1 |     94% |76-\>78, 87-88 |
| adapters/resource-engine-email/src/resource\_engine\_email/\_\_init\_\_.py                               |        7 |        1 |        2 |        1 |     78% |        27 |
| adapters/resource-engine-email/src/resource\_engine\_email/\_http.py                                     |       27 |        2 |        4 |        1 |     90% |30-31, 51-\>53 |
| adapters/resource-engine-email/src/resource\_engine\_email/postmark.py                                   |       55 |        5 |       16 |        5 |     86% |76-\>78, 78-\>80, 80-\>85, 92-93, 122, 124-125 |
| adapters/resource-engine-email/src/resource\_engine\_email/sendgrid.py                                   |       66 |        3 |       30 |       11 |     85% |58-\>60, 60-\>62, 63-\>65, 65-\>67, 73-\>75, 76-\>78, 78-\>82, 80-\>82, 82-\>87, 116-117, 123 |
| adapters/resource-engine-gcp/src/resource\_engine\_gcp/\_\_init\_\_.py                                   |        9 |        1 |        2 |        1 |     82% |        31 |
| adapters/resource-engine-gcp/src/resource\_engine\_gcp/bigquery.py                                       |      100 |       17 |       42 |       13 |     79% |33, 35, 37, 39, 43-44, 46, 54, 61, 65, 69, 71, 125, 145, 158, 174-175 |
| adapters/resource-engine-gcp/src/resource\_engine\_gcp/firestore.py                                      |      234 |       28 |      102 |       15 |     86% |60, 71, 73, 75, 91, 93, 141, 146-149, 156, 158-159, 165, 170-174, 243, 309-310, 380-381, 434-435, 442 |
| adapters/resource-engine-gcp/src/resource\_engine\_gcp/pubsub.py                                         |       29 |        5 |       10 |        1 |     74% |     52-56 |
| adapters/resource-engine-gcp/src/resource\_engine\_gcp/pubsub\_source.py                                 |       58 |        4 |        6 |        2 |     91% |56-57, 73-\>exit, 84-\>exit, 115-116 |
| adapters/resource-engine-gcp/src/resource\_engine\_gcp/storage.py                                        |      160 |       51 |       38 |       10 |     66% |47-61, 113, 123-124, 139, 148-160, 167, 169-\>172, 199, 203, 211, 229, 237, 242, 247-\>234, 260-291, 297-299, 305-311 |
| adapters/resource-engine-http/src/resource\_engine\_http/audit.py                                        |       68 |        1 |       20 |        2 |     97% |108-\>110, 123 |
| adapters/resource-engine-http/src/resource\_engine\_http/auth.py                                         |       47 |        1 |        8 |        1 |     96% |        62 |
| adapters/resource-engine-http/src/resource\_engine\_http/rest.py                                         |      137 |        3 |       14 |        2 |     97% |147, 195-\>exit, 220-221 |
| adapters/resource-engine-http/src/resource\_engine\_http/soap.py                                         |      107 |        4 |        8 |        1 |     96% |116-117, 122, 198 |
| adapters/resource-engine-http/src/resource\_engine\_http/webhook.py                                      |       53 |        2 |        6 |        0 |     97% |     88-89 |
| adapters/resource-engine-jinja/src/resource\_engine\_jinja/\_\_init\_\_.py                               |      106 |        7 |       16 |        4 |     91% |114, 164-\>163, 185-187, 200, 208, 212 |
| adapters/resource-engine-oidc/src/resource\_engine\_oidc/introspection.py                                |      122 |        7 |       36 |        8 |     91% |107-\>111, 128, 157, 175, 177, 184, 192-193, 200-\>202, 202-\>exit |
| adapters/resource-engine-oidc/src/resource\_engine\_oidc/providers.py                                    |       87 |        2 |       22 |        2 |     96% |  193, 303 |
| adapters/resource-engine-oidc/src/resource\_engine\_oidc/sender.py                                       |      131 |        6 |       54 |        5 |     94% |74, 143, 148, 157, 206, 214 |
| adapters/resource-engine-oidc/src/resource\_engine\_oidc/verifier.py                                     |      125 |       17 |       24 |        2 |     87% |91-94, 107, 146, 159-164, 192, 199-202 |
| adapters/resource-engine-opa/src/resource\_engine\_opa/bundle.py                                         |       47 |        0 |       12 |        1 |     98% |  97-\>105 |
| adapters/resource-engine-opa/src/resource\_engine\_opa/engine.py                                         |       63 |        3 |       20 |        1 |     95% |98, 122-123 |
| adapters/resource-engine-opa/src/resource\_engine\_opa/ucast.py                                          |       39 |        3 |       22 |        3 |     90% |36, 49, 52 |
| adapters/resource-engine-openfga/src/resource\_engine\_openfga/engine.py                                 |      118 |       14 |       44 |        4 |     86% |29-34, 88-\>94, 134, 156, 203-204, 228-229, 240-241 |
| adapters/resource-engine-openfga/src/resource\_engine\_openfga/tuples.py                                 |       30 |        0 |        4 |        2 |     94% |49-\>exit, 55-\>exit |
| adapters/resource-engine-opentelemetry/src/resource\_engine\_opentelemetry/tracing.py                    |       55 |        3 |        8 |        4 |     89% |43-\>exit, 55, 112, 119 |
| adapters/resource-engine-rabbitmq/src/resource\_engine\_rabbitmq/source.py                               |       51 |        0 |       14 |        1 |     98% | 90-\>exit |
| adapters/resource-engine-rabbitmq/src/resource\_engine\_rabbitmq/topology.py                             |       26 |        1 |        6 |        2 |     91% |42-\>52, 53 |
| adapters/resource-engine-redis/src/resource\_engine\_redis/\_\_init\_\_.py                               |       60 |        0 |       10 |        1 |     99% |124-\>exit |
| adapters/resource-engine-s3/src/resource\_engine\_s3/store.py                                            |      115 |        9 |       32 |        7 |     89% |42-\>44, 79, 122-\>131, 145, 163, 175, 193-194, 197, 211-212, 232-\>234 |
| adapters/resource-engine-sap/src/resource\_engine\_sap/advanced\_event\_mesh.py                          |       43 |        0 |        8 |        3 |     94% |101-\>103, 103-\>105, 107-\>109 |
| adapters/resource-engine-sap/src/resource\_engine\_sap/destinations.py                                   |      123 |        6 |       38 |        7 |     91% |54-\>57, 55-\>54, 58-\>74, 67-\>66, 135, 150-151, 182-183, 184-\>178, 226 |
| adapters/resource-engine-sap/src/resource\_engine\_sap/event\_mesh\_source.py                            |       57 |        3 |       14 |        2 |     93% |68-69, 79, 105-\>104 |
| adapters/resource-engine-sap/src/resource\_engine\_sap/odata.py                                          |      269 |       24 |      104 |       28 |     86% |83-84, 86, 88, 90, 92, 94, 101, 103, 109, 113, 118, 147, 149, 151, 156, 163, 171, 177, 179, 187, 193, 230-\>232, 324-\>exit, 346-\>348, 354, 400, 423-\>425, 437-\>439 |
| adapters/resource-engine-sentry/src/resource\_engine\_sentry/\_\_init\_\_.py                             |       39 |        1 |       14 |        3 |     92% |78-\>exit, 92-\>94, 101 |
| adapters/resource-engine-trino/src/resource\_engine\_trino/\_\_init\_\_.py                               |       95 |       22 |       40 |       13 |     73% |34, 36, 40, 42, 44-46, 48, 55, 62-65, 99, 101, 104, 131-132, 150-151, 159-160 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/ai/example.py                           |       16 |        8 |        4 |        0 |     40% |     53-60 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/ai/installer.py                         |      238 |        5 |       96 |        5 |     97% |232-\>234, 271, 289-290, 304, 324, 416-\>415 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/cli.py                                  |      802 |       70 |      196 |       27 |     89% |48, 136, 159, 160-\>163, 163-\>165, 167-170, 218-220, 246-277, 323, 327, 342, 354, 378-\>385, 384, 424, 445-450, 478-481, 523-\>525, 530-\>532, 555, 560-\>564, 562-\>564, 642-\>645, 669-675, 689-690, 917-922, 930, 958-961, 999, 1040-1046, 1063, 1067-1069, 1459 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/client/json\_schema.py                  |      149 |        6 |       78 |        7 |     94% |109, 153, 167, 181, 195, 199, 211-\>210 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/client/typescript.py                    |      539 |       13 |      238 |       38 |     93% |100-\>99, 103, 177-\>176, 228-\>220, 270, 272, 280, 283-284, 286-\>277, 288, 300, 310, 350-\>353, 401-\>407, 407-\>414, 414-\>437, 422-\>437, 437-\>442, 459-\>458, 462, 473-\>475, 475-\>477, 503-\>510, 510-\>516, 516-\>544, 523-\>544, 544-\>550, 555-\>557, 557-\>559, 591-\>598, 602-\>609, 609-\>619, 667, 692-693, 715-\>724, 724-\>727, 823-\>833, 833-\>840 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/code\_deps.py                           |       70 |        2 |       28 |        2 |     96% |   70, 114 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/consumer\_scaffold.py                   |      400 |       51 |      186 |       42 |     83% |53-59, 63-64, 69, 102, 107, 139-140, 146, 158, 165, 208, 211, 219, 221, 229, 234, 237, 268, 277, 302-\>304, 325-326, 333, 339-346, 353, 360, 372-373, 395, 399-402, 415, 423-424, 437, 439, 446, 453-\>452, 455-\>457, 507, 525, 547-\>549, 571, 594-\>596, 598-\>600, 606 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/contracts.py                            |      297 |       32 |      148 |       29 |     85% |83-84, 95, 106, 115, 121, 123, 125, 127, 130-132, 146, 157-158, 162-163, 170, 176-178, 203, 215, 290, 335-\>exit, 387-\>386, 389, 395-\>394, 398, 413-414, 445-446, 449-\>456, 458-\>422, 462-\>464, 494, 523 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/declarations\_check.py                  |       54 |        2 |       26 |        3 |     94% |53, 81-\>44, 106 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/docstrings.py             |       36 |        2 |        8 |        0 |     95% |     48-49 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/generators/ai\_context.py |       72 |        6 |       50 |        4 |     92% |33, 35, 44-46, 128 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/generators/json.py        |        5 |        1 |        0 |        0 |     80% |        12 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/generators/markdown.py    |      377 |       20 |      194 |       15 |     92% |81, 145, 365-373, 374-\>383, 384-\>387, 396, 401-414, 579, 581, 586-\>588, 588-\>582, 618, 628, 632-\>634, 634-\>629 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/generators/site.py        |      169 |        1 |       40 |        2 |     99% |96, 160-\>162 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/graph.py                  |      100 |        1 |       54 |        5 |     96% |40-\>39, 63-\>65, 69-\>73, 119-\>121, 128 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/i18n.py                   |      117 |       43 |       56 |        0 |     58% |54-56, 71, 139-179, 185 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/introspector.py           |      239 |       14 |      114 |       11 |     92% |83-85, 378-\>377, 395-\>394, 431, 437, 442, 475-\>479, 484, 489-\>481, 523-524, 530-\>527, 552-555, 574 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/model.py                  |      266 |        1 |       18 |        0 |     99% |       422 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/validator.py              |       69 |        0 |       42 |        2 |     98% |67-\>65, 126-\>124 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/emails.py                               |       93 |        2 |       40 |        3 |     96% |134-\>132, 154, 158 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/events\_check.py                        |       64 |        2 |       40 |        5 |     93% |79-\>77, 98, 102, 111-\>110, 113-\>110 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/gates\_check.py                         |       62 |        4 |       20 |        2 |     93% |64, 66, 114-115 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/hooks\_check.py                         |      158 |       16 |       66 |        7 |     90% |79-\>77, 113, 129, 133, 140, 156, 163, 175-\>177, 220-221, 228-229, 251-252, 254, 260, 278-279 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/i18n.py                                 |      167 |       10 |       60 |       11 |     90% |80, 116-117, 170, 208-209, 242, 245, 249, 264-\>262, 286-\>291, 310, 311-\>exit |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/loader.py                               |       61 |        3 |       26 |        3 |     93% |55, 73, 91 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/logic\_check.py                         |       75 |        3 |       48 |        5 |     93% |55-\>53, 60, 85, 89, 102-\>101 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/mcp\_server.py                          |      268 |       34 |       94 |       15 |     84% |94-97, 108, 246-\>250, 254-258, 271, 292-\>294, 296-\>298, 302-304, 309, 315, 321-\>323, 324, 334-\>336, 347, 349, 351, 356-361, 365-369, 378, 380, 751-\>753, 772-773 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/scaffold.py                             |      264 |       15 |       98 |       11 |     92% |138, 141, 163, 165, 213, 669, 721-725, 734-\>737, 752, 758, 764-\>766, 795-796 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/scaffold\_parts.py                      |      324 |       42 |      134 |       27 |     84% |88, 93, 98-99, 111-113, 119-121, 163, 181-\>183, 210-211, 217, 343, 356, 360, 409, 411, 422, 428, 430, 455, 468, 471-472, 492, 496-498, 509-\>522, 517-\>511, 519-520, 522-\>534, 530-531, 559, 561, 580, 600-601, 623, 633-634 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/source\_edit.py                         |      261 |       35 |      102 |       25 |     82% |60-62, 83-84, 91, 114, 118-125, 136, 143, 159, 185, 203, 204-\>212, 249, 261, 263, 276, 287-296, 313-\>312, 349, 376, 378-\>385, 384, 387, 400, 414 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/upgrade/\_\_init\_\_.py                 |       63 |        4 |       24 |        3 |     92% |73, 89-90, 105, 112-\>109 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/upgrade/codemod.py                      |      142 |        3 |       96 |       12 |     94% |34-\>42, 72-\>61, 84-\>76, 103, 127-\>121, 148-\>147, 152-\>151, 172, 175-\>170, 178-\>170, 188-\>185, 195 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/upgrade/project.py                      |       94 |        5 |       24 |        1 |     93% |141-143, 156-157 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/upgrade/rules.py                        |       65 |        7 |       10 |        3 |     87% |45, 77, 95, 100, 103, 116-117 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/worker.py                               |       55 |        8 |       18 |        3 |     82% |28, 40-\>42, 65-71 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/access.py                                 |       46 |        0 |        6 |        1 |     98% | 75-\>exit |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/auth.py                                   |       72 |        7 |       26 |        1 |     90% |29-33, 83-\>87, 89-90 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/authz.py                                  |       51 |        3 |        8 |        3 |     90% |63, 93, 96 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/caching.py                                |       72 |        4 |       24 |        4 |     90% |54, 56, 60, 75-\>78, 78-\>80, 101 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/documents.py                              |       67 |        1 |       14 |        4 |     94% |85-\>118, 104, 118-\>156, 207-\>209 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/email\_events.py                          |       34 |        3 |       10 |        1 |     91% | 37, 41-42 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/errors.py                                 |       77 |        2 |       28 |        3 |     95% |65, 119-\>126, 158 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/explorer/\_\_init\_\_.py                  |      148 |        3 |       48 |        5 |     96% |126, 158, 260-\>256, 381-\>383, 416, 425-\>exit |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/explorer/data.py                          |       43 |        1 |       24 |        1 |     97% |        64 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/explorer/events.py                        |       80 |        6 |       24 |        6 |     88% |70, 120-\>143, 156-\>158, 160, 162-163, 166-167, 172-\>176 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/explorer/jobs.py                          |       60 |        1 |       10 |        1 |     97% |       103 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/exports.py                                |       67 |        3 |       10 |        3 |     92% |90-91, 100-\>102, 111 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/i18n.py                                   |       32 |        0 |       10 |        1 |     98% |   48-\>54 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/router.py                                 |      310 |        2 |      110 |        7 |     98% |140, 149-\>152, 330, 465-\>471, 856-\>852, 897-\>899, 956-\>958, 1090-\>1094 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/versioning.py                             |       28 |        2 |       10 |        1 |     92% |     33-34 |
| packages/resource-engine-graphql/src/resource\_engine\_graphql/execution.py                              |      280 |       17 |      122 |       18 |     90% |58-62, 64-\>63, 120-\>111, 123-\>111, 138-\>140, 165, 212, 214, 228, 241, 247-\>249, 250-\>234, 253-\>234, 309, 319-\>321, 392, 395-396, 470-471, 484-\>486, 488, 494-\>exit |
| packages/resource-engine-graphql/src/resource\_engine\_graphql/http.py                                   |       64 |        8 |       16 |        5 |     84% |22, 76, 79, 81, 86, 99-100, 102 |
| packages/resource-engine-graphql/src/resource\_engine\_graphql/schema.py                                 |      484 |       30 |      190 |       27 |     91% |98, 108-109, 113-115, 123, 218, 229, 234, 238, 240, 252, 259, 261, 264, 316, 370, 484, 493, 533, 588-\>587, 590-\>587, 683, 780, 784, 846, 919-\>916, 954, 966, 976-977, 1008-\>1010, 1054 |
| packages/resource-engine-graphql/src/resource\_engine\_graphql/ws.py                                     |      119 |       36 |       42 |       12 |     68% |50-51, 67-69, 77, 80-81, 84, 99-100, 105-108, 117-118, 123, 125-126, 130-131, 136-143, 145-153, 165-166, 172, 183 |
| packages/resource-engine-mcp/src/resource\_engine\_mcp/server.py                                         |      260 |       22 |       80 |       10 |     90% |73-74, 76, 110, 122, 237-238, 274, 370-372, 427, 433-438, 462-\>472, 464-\>472, 511, 514-515, 525, 537-538 |
| packages/resource-engine-mcp/src/resource\_engine\_mcp/tools.py                                          |      309 |        5 |      106 |        9 |     97% |145, 148, 161-\>164, 177, 186, 193-\>195, 296, 488-\>490, 576-\>579 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/activity.py                         |      139 |        1 |       20 |        2 |     98% |239, 258-\>251 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/authz.py                            |       23 |        0 |        6 |        1 |     97% | 94-\>exit |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/inbox.py                            |       34 |        1 |        6 |        2 |     92% |42, 51-\>exit |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/migration\_checks.py                |      134 |       11 |       56 |        8 |     90% |82-83, 111, 121, 157, 170, 188-189, 191, 206, 208 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/migrations.py                       |       44 |        7 |        6 |        2 |     82% |39, 55-56, 64-73 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/outbox.py                           |       61 |        2 |       10 |        4 |     92% |60, 133, 143-\>exit, 152-\>exit |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/polymorphism.py                     |       23 |        2 |        6 |        2 |     86% |    51, 55 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/repository.py                       |      140 |        5 |       58 |        6 |     94% |162, 178-\>179, 191, 200, 203, 215 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/schema.py                           |       51 |        0 |       14 |        2 |     97% |151-\>153, 153-\>155 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/search.py                           |       68 |        4 |       10 |        0 |     95% |73-74, 116-117 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/suppressions.py                     |       45 |        1 |        2 |        1 |     96% |        44 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/unit\_of\_work.py                   |       83 |        6 |       14 |        4 |     90% |50, 77-78, 87, 95, 104 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/views.py                            |       43 |        2 |       14 |        2 |     93% |    32, 52 |
| packages/resource-engine/src/resource\_engine/application/chains.py                                      |       91 |        7 |       40 |        4 |     92% |82, 87, 101-104, 121 |
| packages/resource-engine/src/resource\_engine/application/context.py                                     |       62 |        3 |        2 |        1 |     94% |138, 145-146 |
| packages/resource-engine/src/resource\_engine/application/hooks.py                                       |      129 |        4 |       40 |        3 |     96% |47, 97, 159, 230 |
| packages/resource-engine/src/resource\_engine/application/idempotency.py                                 |      139 |        5 |       40 |        6 |     94% |113, 124, 126, 130, 260, 273-\>268 |
| packages/resource-engine/src/resource\_engine/application/manager.py                                     |     1147 |       46 |      392 |       32 |     95% |175, 290, 376, 499, 527-528, 536, 545, 573-\>575, 602-604, 613-615, 706-707, 714, 844, 877, 887-\>899, 926, 929, 958-\>951, 1104-1105, 1134-1135, 1203, 1224, 1377-1378, 1423-\>1424, 1481, 1542-1543, 1562, 1577, 1610, 1647, 1696-\>1697, 1709, 2145, 2223, 2228, 2250, 2253-\>2255, 2260, 2268, 2296-2297, 2312 |
| packages/resource-engine/src/resource\_engine/application/registry.py                                    |       69 |        3 |       20 |        2 |     94% |59, 126, 137 |
| packages/resource-engine/src/resource\_engine/application/relations.py                                   |      226 |        9 |       90 |        7 |     95% |100, 118, 138, 259, 328-329, 378, 411, 413 |
| packages/resource-engine/src/resource\_engine/application/resource.py                                    |      472 |       21 |      234 |       25 |     93% |217-\>216, 222-\>221, 242-\>236, 371, 403, 426, 429, 437, 440, 453, 456, 481, 502, 521, 523, 555, 578, 605, 810, 877, 886, 891, 936, 944-\>952, 1023 |
| packages/resource-engine/src/resource\_engine/application/searching.py                                   |       76 |        1 |       24 |        1 |     98% |       149 |
| packages/resource-engine/src/resource\_engine/application/slots.py                                       |       37 |        4 |        8 |        4 |     82% |60, 62, 64, 66 |
| packages/resource-engine/src/resource\_engine/application/state\_machines.py                             |       97 |        7 |       20 |        4 |     91% |103, 139, 152-153, 157, 176, 184 |
| packages/resource-engine/src/resource\_engine/application/timers.py                                      |      140 |        3 |       34 |        2 |     97% |90, 265, 320 |
| packages/resource-engine/src/resource\_engine/application/transaction.py                                 |       69 |        2 |        4 |        0 |     97% |  102, 118 |
| packages/resource-engine/src/resource\_engine/application/views.py                                       |      106 |       10 |       54 |        7 |     87% |119-\>114, 130, 155-159, 171, 174, 204, 222 |
| packages/resource-engine/src/resource\_engine/audit/export.py                                            |      117 |        6 |       18 |        3 |     92% |62-\>64, 96, 110, 132-133, 137-138 |
| packages/resource-engine/src/resource\_engine/audit/history.py                                           |       86 |        4 |       42 |        4 |     92% |51-53, 76, 102-\>110, 108-\>102 |
| packages/resource-engine/src/resource\_engine/audit/janitor.py                                           |      151 |        7 |       58 |        4 |     95% |130-\>136, 157-\>162, 241, 247, 248-\>exit, 250-254 |
| packages/resource-engine/src/resource\_engine/audit/recorder.py                                          |       72 |        1 |       34 |        3 |     96% |55, 72-\>71, 78-\>77 |
| packages/resource-engine/src/resource\_engine/audit/seal.py                                              |      155 |        0 |       42 |        1 |     99% | 235-\>227 |
| packages/resource-engine/src/resource\_engine/audit/sink.py                                              |       43 |        1 |       12 |        1 |     96% |        34 |
| packages/resource-engine/src/resource\_engine/authz/apikeys.py                                           |      154 |        1 |       36 |        3 |     98% |136, 159-\>158, 280-\>285 |
| packages/resource-engine/src/resource\_engine/authz/catalog.py                                           |      163 |        3 |       78 |        4 |     97% |78, 88-\>103, 92, 279 |
| packages/resource-engine/src/resource\_engine/authz/conditions.py                                        |      276 |       29 |      158 |       19 |     88% |76, 110, 119-121, 149-150, 156-157, 169-170, 174, 176-179, 182-183, 191, 193, 197, 222, 229, 231, 238, 240, 242, 244, 263-264 |
| packages/resource-engine/src/resource\_engine/authz/config.py                                            |       32 |        2 |        6 |        2 |     89% |    72, 75 |
| packages/resource-engine/src/resource\_engine/authz/evaluator.py                                         |      215 |        3 |       90 |        3 |     98% |104-105, 187, 265-\>279, 280-\>293 |
| packages/resource-engine/src/resource\_engine/authz/external.py                                          |      136 |        8 |       60 |        7 |     91% |56, 61, 63, 65, 67, 208-209, 229 |
| packages/resource-engine/src/resource\_engine/authz/fields.py                                            |       27 |        2 |        8 |        2 |     89% |    23, 27 |
| packages/resource-engine/src/resource\_engine/authz/resources.py                                         |      141 |        4 |       40 |        4 |     94% |194, 231-\>232, 243, 250-251 |
| packages/resource-engine/src/resource\_engine/authz/roles.py                                             |       58 |        2 |       16 |        1 |     96% |     77-78 |
| packages/resource-engine/src/resource\_engine/cache.py                                                   |       81 |        9 |       14 |        1 |     87% |59, 91-95, 132-135 |
| packages/resource-engine/src/resource\_engine/calls.py                                                   |       44 |        0 |        8 |        1 |     98% |   62-\>64 |
| packages/resource-engine/src/resource\_engine/capabilities.py                                            |       70 |        3 |       32 |        2 |     95% |122-124, 128-\>130, 132-\>134 |
| packages/resource-engine/src/resource\_engine/composite.py                                               |      166 |        8 |       34 |        7 |     92% |139-\>143, 161-\>165, 173, 178, 186, 208-\>202, 214-215, 250-252 |
| packages/resource-engine/src/resource\_engine/documents/content.py                                       |       32 |        0 |       12 |        1 |     98% |   21-\>20 |
| packages/resource-engine/src/resource\_engine/documents/janitor.py                                       |       55 |        2 |       14 |        3 |     93% |85, 86-\>88, 89 |
| packages/resource-engine/src/resource\_engine/documents/manager.py                                       |      335 |       23 |       76 |       15 |     90% |97-\>95, 99, 160, 189-190, 250-\>249, 288, 385, 392, 448, 489, 529, 569, 587, 612, 615, 672, 694-698, 702-704 |
| packages/resource-engine/src/resource\_engine/documents/model.py                                         |       61 |        2 |        2 |        1 |     95% |     79-80 |
| packages/resource-engine/src/resource\_engine/documents/pipeline.py                                      |       50 |        2 |       12 |        2 |     94% |    71, 88 |
| packages/resource-engine/src/resource\_engine/documents/processors.py                                    |      151 |        7 |       50 |        5 |     94% |97-\>99, 118, 191, 233-234, 271, 278, 281 |
| packages/resource-engine/src/resource\_engine/email.py                                                   |      177 |       12 |       46 |        4 |     91% |273-276, 355-357, 370, 376, 382, 402-403 |
| packages/resource-engine/src/resource\_engine/errors.py                                                  |      152 |        0 |       12 |        2 |     99% |43-\>45, 60-\>62 |
| packages/resource-engine/src/resource\_engine/explorer.py                                                |       35 |        0 |       14 |        4 |     92% |79-\>81, 81-\>83, 83-\>87, 106-\>108 |
| packages/resource-engine/src/resource\_engine/exports.py                                                 |      314 |       18 |       88 |       13 |     92% |118, 121-\>99, 131, 133, 138, 145, 161-\>163, 170-171, 172-\>exit, 566, 576, 585-\>581, 600-603, 620, 646-649, 686-\>exit |
| packages/resource-engine/src/resource\_engine/generation.py                                              |       77 |        6 |       24 |        4 |     88% |68-71, 100, 134, 217-\>219 |
| packages/resource-engine/src/resource\_engine/i18n.py                                                    |      131 |        6 |       54 |        5 |     94% |110, 140, 143, 145, 155-\>157, 218, 233 |
| packages/resource-engine/src/resource\_engine/jobs.py                                                    |      270 |       11 |       86 |        9 |     94% |244, 273-276, 314, 356-\>exit, 375-\>exit, 381-382, 426-\>exit, 438-\>exit, 446-447, 453-\>exit, 460 |
| packages/resource-engine/src/resource\_engine/logs.py                                                    |       93 |        2 |       36 |        4 |     95% |99-\>98, 101-\>103, 147, 149 |
| packages/resource-engine/src/resource\_engine/messaging/asyncapi.py                                      |      200 |        5 |       78 |        5 |     96% |106-\>110, 109, 368-369, 391, 520 |
| packages/resource-engine/src/resource\_engine/messaging/consumer.py                                      |       72 |        2 |       24 |        2 |     96% |   69, 136 |
| packages/resource-engine/src/resource\_engine/messaging/delivery.py                                      |       54 |        3 |        8 |        2 |     92% |46-\>exit, 95, 114-115 |
| packages/resource-engine/src/resource\_engine/messaging/envelope.py                                      |       88 |        6 |       34 |        4 |     90% |134, 136, 138, 143-145 |
| packages/resource-engine/src/resource\_engine/messaging/hub.py                                           |       89 |       10 |       20 |        2 |     89% |60, 105-106, 110-116, 139-140, 144-\>exit |
| packages/resource-engine/src/resource\_engine/messaging/inbound.py                                       |       39 |        2 |        6 |        0 |     96% |     56-57 |
| packages/resource-engine/src/resource\_engine/messaging/inspection.py                                    |       51 |        2 |        8 |        2 |     93% |    55, 72 |
| packages/resource-engine/src/resource\_engine/messaging/janitor.py                                       |       74 |        9 |       24 |        2 |     87% |89-\>86, 109-116, 131 |
| packages/resource-engine/src/resource\_engine/messaging/live.py                                          |       76 |        7 |       26 |        5 |     88% |93-94, 117, 125, 130, 132, 161 |
| packages/resource-engine/src/resource\_engine/messaging/processing.py                                    |      183 |        6 |       46 |        2 |     97% |266, 275-\>278, 284, 333-336 |
| packages/resource-engine/src/resource\_engine/messaging/publishing.py                                    |      147 |        5 |       32 |        4 |     95% |98, 196, 244, 264-265 |
| packages/resource-engine/src/resource\_engine/messaging/relay.py                                         |       52 |        7 |        8 |        1 |     80% | 43, 79-84 |
| packages/resource-engine/src/resource\_engine/messaging/worker.py                                        |       99 |       20 |       30 |        2 |     80% |29-30, 65, 142-148, 152-166 |
| packages/resource-engine/src/resource\_engine/nosql.py                                                   |      198 |       22 |       64 |       11 |     85% |54-55, 64-67, 76-79, 91-93, 100, 105-\>108, 187-189, 200, 212, 357, 359, 368, 380-\>382 |
| packages/resource-engine/src/resource\_engine/ports/cache.py                                             |        9 |        6 |        0 |        0 |     33% |9-11, 17-25, 35 |
| packages/resource-engine/src/resource\_engine/ports/identity.py                                          |       38 |        2 |        0 |        0 |     95% |    54, 58 |
| packages/resource-engine/src/resource\_engine/processes.py                                               |      200 |       12 |       62 |        9 |     92% |107, 176, 181, 192, 206, 289-\>290, 314-\>exit, 373-378, 382, 395-\>397 |
| packages/resource-engine/src/resource\_engine/querying.py                                                |      187 |       11 |       60 |        6 |     92% |131, 135, 140, 154, 189, 226, 232-234, 308, 312 |
| packages/resource-engine/src/resource\_engine/ratelimit.py                                               |       96 |        4 |       28 |        3 |     93% |75-77, 177, 192-\>exit |
| packages/resource-engine/src/resource\_engine/reporting.py                                               |       88 |        6 |       32 |        3 |     92% |112, 153, 164-165, 193, 217 |
| packages/resource-engine/src/resource\_engine/schedules.py                                               |      123 |        3 |       54 |        3 |     97% |123, 133, 158 |
| packages/resource-engine/src/resource\_engine/schema\_examples.py                                        |       41 |        6 |       30 |        6 |     83% |20, 24, 26, 30, 42, 47 |
| packages/resource-engine/src/resource\_engine/templates.py                                               |       75 |        2 |       18 |        1 |     97% |   131-132 |
| packages/resource-engine/src/resource\_engine/tenancy.py                                                 |       34 |        1 |       16 |        1 |     96% |        34 |
| packages/resource-engine/src/resource\_engine/testing/activity.py                                        |       74 |        0 |       12 |        1 |     99% | 78-\>exit |
| packages/resource-engine/src/resource\_engine/testing/contracts.py                                       |      913 |        9 |       68 |        6 |     98% |90, 258, 412-413, 423, 435-436, 531, 775 |
| packages/resource-engine/src/resource\_engine/testing/memory.py                                          |      377 |        7 |       78 |        7 |     97% |160, 413, 448, 458, 464, 470, 476, 570-\>569 |
| packages/resource-engine/src/resource\_engine/testing/storage.py                                         |       66 |        1 |       10 |        1 |     97% |       100 |
| packages/resource-engine/src/resource\_engine/tracing.py                                                 |       82 |        4 |       10 |        2 |     93% |87, 89-91, 120-\>124 |
| packages/resource-engine/src/resource\_engine/translatable.py                                            |       27 |        2 |       12 |        2 |     90% |    50, 55 |
| packages/resource-engine/src/resource\_engine/versions.py                                                |       64 |        4 |       14 |        0 |     92% |118, 127-129 |
| **TOTAL**                                                                                                | **27084** | **1599** | **8420** | **1084** | **92%** |           |

86 files skipped due to complete coverage.


## Setup coverage badge

Below are examples of the badges you can use in your main branch `README` file.

### Direct image

[![Coverage badge](https://raw.githubusercontent.com/EloiSans/python-resource-engine/python-coverage-comment-action-data/badge.svg)](https://htmlpreview.github.io/?https://github.com/EloiSans/python-resource-engine/blob/python-coverage-comment-action-data/htmlcov/index.html)

This is the one to use if your repository is private or if you don't want to customize anything.

### [Shields.io](https://shields.io) Json Endpoint

[![Coverage badge](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/EloiSans/python-resource-engine/python-coverage-comment-action-data/endpoint.json)](https://htmlpreview.github.io/?https://github.com/EloiSans/python-resource-engine/blob/python-coverage-comment-action-data/htmlcov/index.html)

Using this one will allow you to [customize](https://shields.io/endpoint) the look of your badge.
It won't work with private repositories. It won't be refreshed more than once per five minutes.

### [Shields.io](https://shields.io) Dynamic Badge

[![Coverage badge](https://img.shields.io/badge/dynamic/json?color=brightgreen&label=coverage&query=%24.message&url=https%3A%2F%2Fraw.githubusercontent.com%2FEloiSans%2Fpython-resource-engine%2Fpython-coverage-comment-action-data%2Fendpoint.json)](https://htmlpreview.github.io/?https://github.com/EloiSans/python-resource-engine/blob/python-coverage-comment-action-data/htmlcov/index.html)

This one will always be the same color. It won't work for private repos. I'm not even sure why we included it.

## What is that?

This branch is part of the
[python-coverage-comment-action](https://github.com/marketplace/actions/python-coverage-comment)
GitHub Action. All the files in this branch are automatically generated and may be
overwritten at any moment.