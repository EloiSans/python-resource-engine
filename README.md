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
| adapters/resource-engine-cedar/src/resource\_engine\_cedar/schema.py                                     |      118 |        5 |       60 |        4 |     95% |73-74, 106, 111, 115 |
| adapters/resource-engine-cedar/src/resource\_engine\_cedar/translate.py                                  |      148 |       24 |       84 |       17 |     81% |66, 79, 83, 110, 116, 122, 128, 139, 141-143, 148, 151, 165, 168, 172, 174, 183, 191-194, 203-204 |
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
| adapters/resource-engine-http/src/resource\_engine\_http/outbound.py                                     |       47 |        5 |        6 |        2 |     87% |42-44, 73, 80 |
| adapters/resource-engine-http/src/resource\_engine\_http/rest.py                                         |      137 |        3 |       14 |        2 |     97% |147, 195-\>exit, 220-221 |
| adapters/resource-engine-http/src/resource\_engine\_http/soap.py                                         |      107 |        4 |        8 |        1 |     96% |116-117, 122, 198 |
| adapters/resource-engine-http/src/resource\_engine\_http/testing.py                                      |      120 |        5 |       32 |        6 |     93% |94-\>96, 96-\>98, 98-\>100, 113-115, 150-\>152, 209, 250 |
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
| adapters/resource-engine-redis/src/resource\_engine\_redis/\_\_init\_\_.py                               |       77 |        0 |        8 |        1 |     99% |180-\>exit |
| adapters/resource-engine-s3/src/resource\_engine\_s3/store.py                                            |      115 |        9 |       32 |        7 |     89% |42-\>44, 79, 122-\>131, 145, 163, 175, 193-194, 197, 211-212, 232-\>234 |
| adapters/resource-engine-sap/src/resource\_engine\_sap/advanced\_event\_mesh.py                          |       43 |        0 |        8 |        3 |     94% |101-\>103, 103-\>105, 107-\>109 |
| adapters/resource-engine-sap/src/resource\_engine\_sap/destinations.py                                   |      123 |        6 |       38 |        7 |     91% |54-\>57, 55-\>54, 58-\>74, 67-\>66, 135, 150-151, 182-183, 184-\>178, 226 |
| adapters/resource-engine-sap/src/resource\_engine\_sap/event\_mesh\_source.py                            |       57 |        3 |       14 |        2 |     93% |68-69, 79, 105-\>104 |
| adapters/resource-engine-sap/src/resource\_engine\_sap/odata.py                                          |      269 |       24 |      104 |       28 |     86% |83-84, 86, 88, 90, 92, 94, 101, 103, 109, 113, 118, 147, 149, 151, 156, 163, 171, 177, 179, 187, 193, 230-\>232, 324-\>exit, 346-\>348, 354, 400, 423-\>425, 437-\>439 |
| adapters/resource-engine-sentry/src/resource\_engine\_sentry/\_\_init\_\_.py                             |       39 |        1 |       14 |        3 |     92% |78-\>exit, 92-\>94, 101 |
| adapters/resource-engine-trino/src/resource\_engine\_trino/\_\_init\_\_.py                               |       95 |       22 |       40 |       13 |     73% |34, 36, 40, 42, 44-46, 48, 55, 62-65, 99, 101, 104, 131-132, 150-151, 159-160 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/ai/example.py                           |       16 |        8 |        4 |        0 |     40% |     53-60 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/ai/installer.py                         |      238 |        5 |       96 |        5 |     97% |232-\>234, 271, 289-290, 304, 324, 416-\>415 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/cli.py                                  |      967 |       90 |      228 |       26 |     89% |48, 137, 160, 161-\>164, 164-\>166, 168-171, 222-224, 250-281, 327, 331, 346, 358, 382-\>389, 388, 428, 449-454, 482-485, 527-\>529, 534-\>536, 610, 615-\>619, 617-\>619, 746-752, 766-767, 995-1000, 1008, 1047-1050, 1176-1182, 1199, 1203-1205, 1267-1291, 1759 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/client/json\_schema.py                  |      149 |        6 |       78 |        7 |     94% |109, 153, 167, 181, 195, 199, 211-\>210 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/client/typescript.py                    |      553 |       13 |      240 |       38 |     94% |100-\>99, 103, 179-\>178, 230-\>222, 283, 285, 293, 296-297, 299-\>290, 301, 313, 323, 363-\>366, 422-\>428, 428-\>435, 435-\>459, 443-\>459, 459-\>464, 481-\>480, 484, 495-\>497, 497-\>499, 526-\>533, 533-\>540, 540-\>568, 547-\>568, 568-\>574, 579-\>581, 581-\>583, 615-\>622, 626-\>633, 633-\>643, 691, 716-717, 739-\>748, 748-\>751, 847-\>857, 857-\>864 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/code\_deps.py                           |       70 |        2 |       28 |        2 |     96% |   70, 114 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/consumer\_scaffold.py                   |      400 |       51 |      186 |       42 |     83% |53-59, 63-64, 69, 102, 107, 139-140, 146, 158, 165, 208, 211, 219, 221, 229, 234, 237, 268, 277, 302-\>304, 325-326, 333, 339-346, 353, 360, 372-373, 395, 399-402, 415, 423-424, 437, 439, 446, 453-\>452, 455-\>457, 507, 525, 547-\>549, 571, 594-\>596, 598-\>600, 606 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/contracts.py                            |      297 |       32 |      148 |       29 |     85% |83-84, 95, 106, 115, 121, 123, 125, 127, 130-132, 146, 157-158, 162-163, 170, 176-178, 203, 215, 290, 335-\>exit, 387-\>386, 389, 395-\>394, 398, 413-414, 445-446, 449-\>456, 458-\>422, 462-\>464, 494, 523 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/declarations\_check.py                  |       59 |        2 |       26 |        3 |     94% |53, 85-\>44, 117 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/docstrings.py             |       36 |        2 |        8 |        0 |     95% |     48-49 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/generators/ai\_context.py |       72 |        6 |       50 |        4 |     92% |33, 35, 44-46, 129 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/generators/api.py         |       31 |        0 |       10 |        1 |     98% |   46-\>48 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/generators/json.py        |        5 |        1 |        0 |        0 |     80% |        12 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/generators/markdown.py    |      660 |       34 |      326 |       31 |     92% |110, 174, 401-409, 410-\>419, 420-\>422, 443, 533, 562-\>564, 574, 581-594, 608, 643, 838, 840, 845-\>847, 847-\>841, 877, 887, 891-\>893, 893-\>888, 1031, 1036, 1055-\>1057, 1057-\>1063, 1072, 1076-\>1087, 1120-1125, 1166-\>1168, 1169, 1171, 1234-\>1236 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/generators/site.py        |      188 |        0 |       44 |        1 |     99% | 196-\>198 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/graph.py                  |      105 |        1 |       62 |        6 |     96% |44-\>43, 65-\>64, 74-\>76, 80-\>84, 130-\>132, 139 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/i18n.py                   |      123 |        4 |       58 |        1 |     97% |54-56, 71, 182-\>185 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/introspector.py           |      361 |       35 |      178 |       18 |     88% |89-91, 447-\>446, 464-\>463, 547-554, 566-571, 594, 604-605, 638, 645, 658, 668, 684, 690, 695, 728-\>732, 737, 742-\>734, 776-777, 783-\>780, 805-808, 827 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/model.py                  |      334 |        1 |       18 |        0 |     99% |       545 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/validator.py              |       90 |        1 |       52 |        3 |     97% |67-\>65, 115, 159-\>157 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/emails.py                               |       93 |        2 |       40 |        3 |     96% |134-\>132, 154, 158 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/events\_check.py                        |       64 |        2 |       40 |        5 |     93% |80-\>78, 99, 103, 112-\>111, 114-\>111 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/gates\_check.py                         |       54 |        2 |       12 |        0 |     97% |   108-109 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/hooks\_check.py                         |      191 |       20 |       84 |       10 |     89% |79-\>77, 114, 130, 134, 141, 163, 167, 186-187, 203, 210, 222-\>224, 268-269, 276-277, 299-300, 302, 308, 326-327 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/i18n.py                                 |      185 |        9 |       66 |       11 |     92% |80, 135, 182, 220-221, 254, 257, 261, 299-\>297, 321-\>326, 345, 346-\>exit |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/ignores.py                              |       54 |        1 |       20 |        1 |     97% |        74 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/listing\_check.py                       |       30 |        3 |        8 |        1 |     89% | 28-29, 41 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/loader.py                               |       61 |        3 |       26 |        3 |     93% |55, 73, 91 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/logic\_check.py                         |      114 |        5 |       74 |        7 |     94% |54, 112-\>110, 123, 127, 151, 155, 168-\>167 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/mcp\_server.py                          |      290 |       36 |      106 |       19 |     84% |94-97, 246-\>250, 254-258, 271, 295, 302, 304-\>306, 312, 313-\>315, 320-\>322, 324-\>326, 330-332, 337, 343, 349-\>351, 352, 362-\>364, 375, 377, 379, 384-389, 393-397, 406, 408, 838-\>840, 859-860 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/qa/api.py                               |       30 |        2 |        4 |        0 |     94% |     41-42 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/qa/lifecycle.py                         |       34 |        2 |        8 |        1 |     93% |     66-67 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/qa/pact.py                              |       40 |        5 |        8 |        2 |     85% |45, 48-49, 91-92 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/qa/permissions.py                       |       25 |        1 |        2 |        1 |     93% |        45 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/qa/properties.py                        |       42 |        6 |       10 |        2 |     85% |41-42, 79-80, 82-83 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/qa/render.py                            |       51 |        6 |       22 |        3 |     85% |31, 40, 60-63 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/qa/report.py                            |      125 |       24 |       32 |        3 |     79% |122, 169, 186-187, 200, 210-233, 239-253 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/related\_check.py                       |      112 |        2 |       46 |        2 |     97% |   86, 102 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/scaffold.py                             |      264 |       15 |       98 |       11 |     92% |138, 141, 163, 165, 213, 669, 721-725, 734-\>737, 752, 758, 764-\>766, 795-796 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/scaffold\_parts.py                      |      326 |       42 |      136 |       27 |     84% |88, 93, 98-99, 111-113, 119-121, 163, 181-\>183, 210-211, 217, 344, 359, 363, 412, 414, 425, 431, 433, 458, 471, 474-475, 495, 499-501, 512-\>525, 520-\>514, 522-523, 525-\>537, 533-534, 562, 564, 583, 603-604, 626, 636-637 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/source\_edit.py                         |      261 |       35 |      102 |       25 |     82% |60-62, 83-84, 91, 114, 118-125, 136, 143, 159, 185, 203, 204-\>212, 249, 261, 263, 276, 287-296, 313-\>312, 349, 376, 378-\>385, 384, 387, 400, 414 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/upgrade/\_\_init\_\_.py                 |       63 |        4 |       24 |        3 |     92% |73, 89-90, 105, 112-\>109 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/upgrade/codemod.py                      |      142 |        3 |       96 |       11 |     94% |34-\>42, 72-\>61, 84-\>76, 103, 127-\>121, 148-\>147, 152-\>151, 172, 175-\>170, 178-\>170, 195 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/upgrade/project.py                      |       94 |        5 |       24 |        1 |     93% |141-143, 156-157 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/upgrade/rules.py                        |       82 |       10 |       20 |        6 |     84% |45, 77, 95, 100, 103, 114, 125, 130, 142-143 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/worker.py                               |       55 |        8 |       18 |        2 |     84% | 28, 65-71 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/access.py                                 |       46 |        0 |        6 |        1 |     98% | 75-\>exit |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/auth.py                                   |       72 |        7 |       26 |        1 |     90% |29-33, 84-\>88, 90-91 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/authz.py                                  |       60 |        3 |       14 |        4 |     91% |67, 98, 109-\>111, 112 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/caching.py                                |       72 |        4 |       24 |        4 |     90% |54, 56, 60, 75-\>78, 78-\>80, 101 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/documents.py                              |      100 |        1 |       26 |        3 |     97% |117, 243-\>249, 300-\>302 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/email\_events.py                          |       34 |        3 |       10 |        1 |     91% | 37, 41-42 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/errors.py                                 |      148 |        6 |       64 |       10 |     92% |75, 90-\>92, 200, 209-\>208, 221-\>222, 229, 234, 255-\>262, 296, 299 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/explorer/\_\_init\_\_.py                  |      154 |        3 |       52 |        5 |     96% |130, 162, 269-\>265, 400-\>402, 436, 445-\>exit |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/explorer/data.py                          |       43 |        1 |       24 |        1 |     97% |        64 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/explorer/events.py                        |       80 |        6 |       24 |        6 |     88% |70, 120-\>143, 156-\>158, 160, 162-163, 166-167, 172-\>176 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/explorer/jobs.py                          |       60 |        1 |       10 |        1 |     97% |       103 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/exports.py                                |       67 |        3 |       10 |        3 |     92% |90-91, 100-\>102, 111 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/i18n.py                                   |       32 |        0 |       10 |        1 |     98% |   48-\>54 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/router.py                                 |      390 |       11 |      134 |        8 |     96% |159, 162-165, 184-185, 199-200, 279, 288-\>291, 474, 603-\>609, 981-\>977, 1087-\>1089, 1231-\>1235 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/schemas.py                                |       64 |        2 |       28 |        1 |     97% |   42, 115 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/security.py                               |      216 |        7 |       72 |        5 |     96% |167, 187, 204, 292-293, 323-324, 336-\>338 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/testing.py                                |      228 |       17 |       54 |       14 |     89% |65-66, 86-87, 119-\>121, 148, 228, 258, 273, 274-\>270, 277, 301, 307, 315, 317, 363-364, 367, 400 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/versioning.py                             |       28 |        2 |       10 |        1 |     92% |     33-34 |
| packages/resource-engine-graphql/src/resource\_engine\_graphql/execution.py                              |      345 |       20 |      154 |       22 |     91% |60-64, 66-\>65, 125-\>118, 134, 183, 197, 209-\>211, 236, 283, 285, 299, 312, 318-\>320, 321-\>305, 324-325, 327-\>305, 386, 396-\>398, 465-\>467, 499, 577-578, 591-\>593, 595, 601-\>exit |
| packages/resource-engine-graphql/src/resource\_engine\_graphql/http.py                                   |       74 |        8 |       22 |        6 |     85% |18, 87-\>90, 109, 112, 114, 119, 132-133, 135 |
| packages/resource-engine-graphql/src/resource\_engine\_graphql/schema.py                                 |      484 |       25 |      190 |       25 |     93% |98, 108-109, 115, 123, 218, 234, 238, 240, 252, 259, 261, 264, 316, 370, 484, 493, 533, 588-\>587, 590-\>587, 683, 846, 919-\>916, 954, 966, 976-977, 1008-\>1010, 1054 |
| packages/resource-engine-graphql/src/resource\_engine\_graphql/ws.py                                     |      204 |       39 |       72 |       15 |     78% |69-\>exit, 95-96, 155-156, 164, 172-173, 176, 201-202, 207-210, 230-231, 236, 238-239, 243-244, 258-264, 279, 307-313, 318-319, 327, 338 |
| packages/resource-engine-mcp/src/resource\_engine\_mcp/server.py                                         |      319 |       25 |       94 |       10 |     91% |79-80, 82, 116, 128, 243-244, 280, 376-378, 433, 439-444, 565-566, 604-\>exit, 616, 639, 642-643, 653, 665-666 |
| packages/resource-engine-mcp/src/resource\_engine\_mcp/tools.py                                          |      312 |        4 |      106 |        8 |     97% |148, 161-\>164, 177, 186, 193-\>195, 301, 493-\>495, 581-\>584 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/activity.py                         |      139 |        1 |       20 |        2 |     98% |239, 258-\>251 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/authz.py                            |       23 |        0 |        6 |        1 |     97% |111-\>exit |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/inbox.py                            |       34 |        1 |        6 |        2 |     92% |42, 51-\>exit |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/migration\_checks.py                |      134 |       11 |       56 |        8 |     90% |82-83, 111, 121, 157, 170, 188-189, 191, 206, 208 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/migrations.py                       |       44 |        7 |        6 |        2 |     82% |39, 55-56, 64-73 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/outbox.py                           |       61 |        2 |       10 |        4 |     92% |60, 133, 143-\>exit, 152-\>exit |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/polymorphism.py                     |       23 |        2 |        6 |        2 |     86% |    51, 55 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/repository.py                       |      233 |        7 |       90 |        7 |     96% |266, 306, 309, 345, 363, 372, 375 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/schema.py                           |       51 |        0 |       14 |        2 |     97% |151-\>153, 153-\>155 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/search.py                           |       68 |        4 |       10 |        0 |     95% |73-74, 116-117 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/suppressions.py                     |       45 |        1 |        2 |        1 |     96% |        44 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/unit\_of\_work.py                   |       94 |        4 |       18 |        4 |     93% |50, 101, 109, 118 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/views.py                            |       43 |        2 |       14 |        2 |     93% |    32, 52 |
| packages/resource-engine/src/resource\_engine/application/chains.py                                      |       91 |        7 |       40 |        4 |     92% |82, 87, 101-104, 121 |
| packages/resource-engine/src/resource\_engine/application/context.py                                     |       62 |        3 |        2 |        1 |     94% |138, 145-146 |
| packages/resource-engine/src/resource\_engine/application/hooks.py                                       |      160 |        4 |       56 |        3 |     97% |47, 137, 229, 300 |
| packages/resource-engine/src/resource\_engine/application/idempotency.py                                 |      140 |        4 |       40 |        6 |     94% |115, 126, 128, 132, 261-\>262, 275-\>270 |
| packages/resource-engine/src/resource\_engine/application/limits.py                                      |       72 |        1 |       26 |        1 |     98% |        44 |
| packages/resource-engine/src/resource\_engine/application/manager.py                                     |     1311 |       43 |      442 |       32 |     96% |193, 307-\>308, 329-\>exit, 412, 546, 567, 588, 636-637, 654, 720-721, 729, 738, 767-\>769, 796-798, 807-809, 900-901, 908, 1038, 1081-\>1093, 1119-\>1120, 1152-\>1145, 1298-1299, 1330, 1435, 1561, 1628-1629, 1733, 1794, 1814, 1829, 1861-\>1862, 1905, 1955, 1967, 2408, 2488, 2493, 2521, 2524-\>2526, 2567-2568, 2583 |
| packages/resource-engine/src/resource\_engine/application/registry.py                                    |       69 |        3 |       20 |        2 |     94% |59, 126, 137 |
| packages/resource-engine/src/resource\_engine/application/relations.py                                   |      226 |        9 |       90 |        7 |     95% |100, 118, 138, 259, 328-329, 378, 411, 413 |
| packages/resource-engine/src/resource\_engine/application/resource.py                                    |      484 |       22 |      240 |       26 |     93% |217-\>216, 222-\>221, 242-\>236, 380, 412, 435, 438, 446, 449, 451, 469, 472, 511, 532, 551, 553, 585, 608, 635, 840, 907, 916, 921, 966, 974-\>982, 1054 |
| packages/resource-engine/src/resource\_engine/application/searching.py                                   |       76 |        1 |       24 |        1 |     98% |       149 |
| packages/resource-engine/src/resource\_engine/application/slots.py                                       |       48 |        4 |       14 |        4 |     87% |73, 75, 77, 79 |
| packages/resource-engine/src/resource\_engine/application/state\_machines.py                             |       97 |        7 |       20 |        4 |     91% |103, 139, 152-153, 157, 176, 184 |
| packages/resource-engine/src/resource\_engine/application/timers.py                                      |      140 |        2 |       34 |        2 |     98% |89-\>90, 265, 320 |
| packages/resource-engine/src/resource\_engine/application/transaction.py                                 |       69 |        2 |        4 |        0 |     97% |  102, 118 |
| packages/resource-engine/src/resource\_engine/application/views.py                                       |      106 |       10 |       54 |        7 |     87% |119-\>114, 130, 155-159, 171, 174, 204, 222 |
| packages/resource-engine/src/resource\_engine/audit/export.py                                            |      117 |        6 |       18 |        3 |     92% |62-\>64, 96, 110, 132-133, 137-138 |
| packages/resource-engine/src/resource\_engine/audit/history.py                                           |       86 |        4 |       42 |        4 |     92% |51-53, 76, 102-\>110, 108-\>102 |
| packages/resource-engine/src/resource\_engine/audit/janitor.py                                           |      151 |        7 |       58 |        4 |     95% |130-\>136, 157-\>162, 241, 247, 248-\>exit, 250-254 |
| packages/resource-engine/src/resource\_engine/audit/recorder.py                                          |       72 |        1 |       34 |        3 |     96% |55, 72-\>71, 78-\>77 |
| packages/resource-engine/src/resource\_engine/audit/seal.py                                              |      155 |        0 |       42 |        1 |     99% | 235-\>227 |
| packages/resource-engine/src/resource\_engine/audit/sink.py                                              |       43 |        1 |       12 |        1 |     96% |        34 |
| packages/resource-engine/src/resource\_engine/authz/apikeys.py                                           |      286 |        2 |       62 |        4 |     98% |246, 269-\>268, 440, 538-\>534 |
| packages/resource-engine/src/resource\_engine/authz/catalog.py                                           |      175 |        3 |       82 |        4 |     97% |78, 88-\>103, 92, 312 |
| packages/resource-engine/src/resource\_engine/authz/conditions.py                                        |      369 |       28 |      214 |       19 |     91% |96, 130, 139-141, 179-180, 191-192, 229-\>exit, 241-242, 250-253, 256-257, 265, 267, 271, 308, 315, 317, 324, 326, 328, 330, 349-350 |
| packages/resource-engine/src/resource\_engine/authz/config.py                                            |       32 |        2 |        6 |        2 |     89% |    72, 75 |
| packages/resource-engine/src/resource\_engine/authz/evaluator.py                                         |      255 |        6 |      108 |        2 |     98% |74-\>76, 116, 148-149, 412-414 |
| packages/resource-engine/src/resource\_engine/authz/external.py                                          |      143 |        8 |       62 |        7 |     92% |61, 66, 68, 70, 72, 228-229, 249 |
| packages/resource-engine/src/resource\_engine/authz/fields.py                                            |       27 |        2 |        8 |        2 |     89% |    23, 27 |
| packages/resource-engine/src/resource\_engine/authz/related.py                                           |      105 |        4 |       56 |        7 |     93% |80, 105, 126, 142-\>144, 166, 173-\>exit, 180-\>182 |
| packages/resource-engine/src/resource\_engine/authz/resources.py                                         |      147 |        4 |       44 |        4 |     95% |129, 215, 252-\>253, 272-273 |
| packages/resource-engine/src/resource\_engine/authz/roles.py                                             |       58 |        2 |       16 |        1 |     96% |     77-78 |
| packages/resource-engine/src/resource\_engine/cache.py                                                   |       81 |        9 |       14 |        1 |     87% |59, 91-95, 132-135 |
| packages/resource-engine/src/resource\_engine/calls.py                                                   |       44 |        0 |        8 |        1 |     98% |   62-\>64 |
| packages/resource-engine/src/resource\_engine/capabilities.py                                            |       71 |        3 |       32 |        2 |     95% |125-127, 131-\>133, 135-\>137 |
| packages/resource-engine/src/resource\_engine/composite.py                                               |      167 |        8 |       34 |        7 |     92% |140-\>144, 162-\>166, 174, 179, 187, 209-\>203, 215-216, 251-253 |
| packages/resource-engine/src/resource\_engine/documents/content.py                                       |       32 |        0 |       12 |        1 |     98% |   21-\>20 |
| packages/resource-engine/src/resource\_engine/documents/janitor.py                                       |       55 |        2 |       14 |        3 |     93% |85, 86-\>88, 89 |
| packages/resource-engine/src/resource\_engine/documents/manager.py                                       |      338 |       22 |       78 |       15 |     91% |98-\>96, 100, 168, 197-198, 258-\>257, 296, 393, 400, 456, 497, 537, 577, 595, 620, 623, 679-\>680, 702-706, 710-712 |
| packages/resource-engine/src/resource\_engine/documents/model.py                                         |       61 |        2 |        2 |        1 |     95% |     79-80 |
| packages/resource-engine/src/resource\_engine/documents/pipeline.py                                      |       50 |        2 |       12 |        2 |     94% |    71, 88 |
| packages/resource-engine/src/resource\_engine/documents/processors.py                                    |      163 |        7 |       54 |        5 |     94% |127-\>129, 160, 241, 283-284, 321, 328, 331 |
| packages/resource-engine/src/resource\_engine/email.py                                                   |      177 |       12 |       46 |        4 |     91% |273-276, 355-357, 370, 376, 382, 402-403 |
| packages/resource-engine/src/resource\_engine/errors.py                                                  |      168 |        2 |       12 |        2 |     98% |28-29, 55-\>57, 72-\>74 |
| packages/resource-engine/src/resource\_engine/explorer.py                                                |       39 |        0 |       16 |        5 |     91% |105-\>107, 107-\>109, 109-\>111, 111-\>115, 134-\>136 |
| packages/resource-engine/src/resource\_engine/exports.py                                                 |      324 |       18 |       90 |       14 |     92% |118, 121-\>99, 131, 133, 138, 145, 161-\>163, 170-171, 172-\>exit, 225-\>exit, 582, 592, 601-\>597, 616-619, 636, 662-665, 702-\>exit |
| packages/resource-engine/src/resource\_engine/generation.py                                              |       77 |        6 |       24 |        4 |     88% |68-71, 100, 134, 217-\>219 |
| packages/resource-engine/src/resource\_engine/i18n.py                                                    |      131 |        6 |       54 |        5 |     94% |110, 140, 143, 145, 155-\>157, 218, 233 |
| packages/resource-engine/src/resource\_engine/jobs.py                                                    |      270 |       12 |       86 |        9 |     94% |244, 273-276, 313-314, 356-\>exit, 375-\>exit, 381-382, 426-\>exit, 438-\>exit, 446-447, 453-\>exit, 460 |
| packages/resource-engine/src/resource\_engine/logs.py                                                    |       93 |        2 |       36 |        4 |     95% |99-\>98, 101-\>103, 147, 149 |
| packages/resource-engine/src/resource\_engine/messaging/asyncapi.py                                      |      190 |        4 |       70 |        4 |     97% |106-\>110, 109, 229, 368-369 |
| packages/resource-engine/src/resource\_engine/messaging/consumer.py                                      |      112 |        3 |       46 |        3 |     96% |86, 175, 239 |
| packages/resource-engine/src/resource\_engine/messaging/consuming.py                                     |      155 |       10 |       38 |        7 |     91% |122-123, 223-\>225, 228-\>230, 246-249, 254, 262-\>264, 294-\>296, 304, 342-351 |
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
| packages/resource-engine/src/resource\_engine/nosql.py                                                   |      199 |       22 |       64 |       11 |     85% |54-55, 64-67, 76-79, 91-93, 100, 105-\>108, 187-189, 200, 212, 359, 361, 370, 382-\>384 |
| packages/resource-engine/src/resource\_engine/ports/identity.py                                          |       39 |        2 |        0 |        0 |     95% |    54, 58 |
| packages/resource-engine/src/resource\_engine/processes.py                                               |      200 |       12 |       62 |        9 |     92% |107, 176, 181, 192, 206, 289-\>290, 314-\>exit, 373-378, 382, 395-\>397 |
| packages/resource-engine/src/resource\_engine/querying.py                                                |      190 |       11 |       62 |        6 |     92% |131, 135, 140, 154, 195, 232, 238-240, 317, 321 |
| packages/resource-engine/src/resource\_engine/ratelimit.py                                               |      146 |        5 |       50 |        4 |     94% |82-84, 241, 291, 309-\>exit |
| packages/resource-engine/src/resource\_engine/reporting.py                                               |       88 |        6 |       32 |        3 |     92% |112, 153, 164-165, 193, 217 |
| packages/resource-engine/src/resource\_engine/schedules.py                                               |      123 |        3 |       54 |        3 |     97% |123, 133, 158 |
| packages/resource-engine/src/resource\_engine/schema\_examples.py                                        |       41 |        6 |       30 |        6 |     83% |20, 24, 26, 30, 42, 47 |
| packages/resource-engine/src/resource\_engine/security/concurrency.py                                    |      159 |        3 |       46 |        2 |     98% |131-\>133, 288-290 |
| packages/resource-engine/src/resource\_engine/security/cors.py                                           |      101 |        4 |       40 |        4 |     94% |150-\>152, 171-\>173, 174, 210-211, 225 |
| packages/resource-engine/src/resource\_engine/security/csrf.py                                           |       68 |        2 |       22 |        3 |     94% |76, 80, 119-\>exit |
| packages/resource-engine/src/resource\_engine/security/headers.py                                        |       85 |        1 |       40 |        1 |     98% |        86 |
| packages/resource-engine/src/resource\_engine/security/outbound.py                                       |      127 |        6 |       54 |        2 |     96% |101, 110-111, 163-164, 183 |
| packages/resource-engine/src/resource\_engine/templates.py                                               |       75 |        2 |       18 |        1 |     97% |   131-132 |
| packages/resource-engine/src/resource\_engine/tenancy.py                                                 |       34 |        1 |       16 |        1 |     96% |        34 |
| packages/resource-engine/src/resource\_engine/testing/activity.py                                        |       74 |        0 |       12 |        1 |     99% | 78-\>exit |
| packages/resource-engine/src/resource\_engine/testing/contracts.py                                       |     1186 |       13 |       86 |        8 |     98% |90, 258, 412-413, 423, 435-436, 531, 775, 2030-2032, 2040 |
| packages/resource-engine/src/resource\_engine/testing/lifecycle.py                                       |      315 |       27 |      148 |       21 |     89% |90, 92, 96, 102, 105, 121-123, 173-175, 249-\>251, 278, 299, 302-\>297, 315, 344, 347, 386, 391, 405-406, 412-413, 426, 432-\>436, 435, 437, 442, 475 |
| packages/resource-engine/src/resource\_engine/testing/memory.py                                          |      387 |        8 |       80 |        8 |     97% |168, 385, 437, 472, 489, 495, 501, 507, 601-\>600 |
| packages/resource-engine/src/resource\_engine/testing/permissions.py                                     |      105 |        2 |       30 |        2 |     97% |70, 99, 184-\>182 |
| packages/resource-engine/src/resource\_engine/testing/properties.py                                      |      248 |       23 |       94 |       19 |     87% |67-68, 70, 77, 80, 100, 105, 114, 251-\>255, 284-285, 293, 316, 328-\>exit, 332, 342, 351-353, 366, 369, 381, 393, 406, 411 |
| packages/resource-engine/src/resource\_engine/testing/storage.py                                         |       66 |        1 |       10 |        1 |     97% |       100 |
| packages/resource-engine/src/resource\_engine/tracing.py                                                 |       82 |        5 |       10 |        2 |     92% |87-91, 120-\>124 |
| packages/resource-engine/src/resource\_engine/translatable.py                                            |       27 |        2 |       12 |        2 |     90% |    50, 55 |
| packages/resource-engine/src/resource\_engine/versions.py                                                |       64 |        4 |       14 |        0 |     92% |118, 127-129 |
| **TOTAL**                                                                                                | **32548** | **1809** | **10224** | **1250** | **92%** |           |

95 files skipped due to complete coverage.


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