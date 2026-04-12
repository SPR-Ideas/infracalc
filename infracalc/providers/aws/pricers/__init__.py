"""AWS pricer registry."""
from infracalc.providers.aws.pricers.compute    import price_ec2_instance, price_ebs_volume, price_autoscaling_group
from infracalc.providers.aws.pricers.database   import price_rds_instance, price_rds_cluster, price_elasticache_cluster, price_elasticache_replication_group
from infracalc.providers.aws.pricers.storage    import price_s3_bucket
from infracalc.providers.aws.pricers.serverless import price_lambda_function
from infracalc.providers.aws.pricers.network    import price_alb, price_classic_elb, price_nat_gateway, price_eip
from infracalc.providers.aws.pricers.containers import price_eks_cluster, price_eks_node_group, price_ecr_repository
from infracalc.providers.aws.pricers.managed    import (
    price_msk_cluster, price_dynamodb_table, price_sqs_queue,
    price_sns_topic, price_kinesis_stream, price_cloudfront_distribution,
)

# Maps lowercase AWS resource type → pricer function
PRICERS: dict = {
    "aws::ec2::instance":                               price_ec2_instance,
    "aws::ec2::volume":                                 price_ebs_volume,
    "aws::autoscaling::autoscalinggroup":               price_autoscaling_group,
    "aws::rds::dbinstance":                             price_rds_instance,
    "aws::rds::dbcluster":                              price_rds_cluster,
    "aws::elasticache::cachecluster":                   price_elasticache_cluster,
    "aws::elasticache::replicationgroup":               price_elasticache_replication_group,
    "aws::s3::bucket":                                  price_s3_bucket,
    "aws::lambda::function":                            price_lambda_function,
    "aws::elasticloadbalancingv2::loadbalancer":        price_alb,
    "aws::elasticloadbalancing::loadbalancer":          price_classic_elb,
    "aws::ec2::natgateway":                             price_nat_gateway,
    "aws::ec2::eip":                                    price_eip,
    "aws::eks::cluster":                                price_eks_cluster,
    "aws::eks::nodegroup":                              price_eks_node_group,
    "aws::ecr::repository":                             price_ecr_repository,
    "aws::msk::cluster":                                price_msk_cluster,
    "aws::dynamodb::table":                             price_dynamodb_table,
    "aws::sqs::queue":                                  price_sqs_queue,
    "aws::sns::topic":                                  price_sns_topic,
    "aws::kinesis::stream":                             price_kinesis_stream,
    "aws::cloudfront::distribution":                    price_cloudfront_distribution,
}

# Resource types that are always free (no pricer needed)
FREE_RESOURCES: set[str] = {
    "aws::ec2::vpc",
    "aws::ec2::subnet",
    "aws::ec2::routetable",
    "aws::ec2::securitygroup",
    "aws::ec2::internetgateway",
    "aws::ec2::vpcendpoint",
    "aws::ecs::cluster",          # cluster itself is free; Fargate tasks billed separately
    "aws::iam::role",
    "aws::iam::policy",
    "aws::iam::instanceprofile",
    "aws::cloudwatch::loggroup",
    "aws::cloudwatch::alarm",
}
